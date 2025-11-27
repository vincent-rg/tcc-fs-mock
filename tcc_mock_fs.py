#!/usr/bin/env python3
"""
TCC Mock Filesystem Tool

Creates a mock filesystem structure for testing TUXEDO Control Center without
requiring actual hardware access. Monitors file writes and simulates kernel
behavior for reactive files.
"""

import argparse
import contextlib
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileModifiedEvent


class CPUListManager:
    """Manages CPU online/offline list formatting (e.g., '0-3,5-7')."""

    @staticmethod
    def format_cpu_list(cpu_ids: List[int]) -> str:
        """Convert list of CPU IDs to range format (e.g., [0,1,2,5,6] -> '0-2,5-6')."""
        if not cpu_ids:
            return ""

        cpu_ids = sorted(cpu_ids)
        ranges = []
        start = cpu_ids[0]
        end = cpu_ids[0]

        for cpu_id in cpu_ids[1:]:
            if cpu_id == end + 1:
                end = cpu_id
            else:
                if start == end:
                    ranges.append(str(start))
                else:
                    ranges.append(f"{start}-{end}")
                start = cpu_id
                end = cpu_id

        if start == end:
            ranges.append(str(start))
        else:
            ranges.append(f"{start}-{end}")

        return ",".join(ranges)

    @staticmethod
    def parse_cpu_list(cpu_list_str: str) -> List[int]:
        """Parse range format to list of CPU IDs (e.g., '0-2,5-6' -> [0,1,2,5,6])."""
        if not cpu_list_str:
            return []

        cpu_ids = []
        for part in cpu_list_str.split(','):
            if '-' in part:
                start, end = map(int, part.split('-'))
                cpu_ids.extend(range(start, end + 1))
            else:
                cpu_ids.append(int(part))

        return sorted(cpu_ids)


class MockFilesystem:
    """Manages the mock filesystem structure and state."""

    def __init__(self, root_path: Path, profile: Dict[str, Any]):
        self.root = root_path
        self.profile = profile
        self.state = self._init_state()
        self.logger = logging.getLogger(__name__)

    def _init_state(self) -> Dict[str, Any]:
        """Initialize internal state from profile."""
        return {
            'cpu_online': self.profile['cpu']['online'].copy(),
            'cpu_data': {cpu['id']: cpu.copy() for cpu in self.profile['cpu']['cpus']}
        }

    def create_filesystem(self):
        """Create all directories and files from profile."""
        self.logger.info("Creating mock filesystem structure...")

        # Create base directories
        (self.root / 'sys').mkdir(parents=True, exist_ok=True)
        (self.root / 'proc').mkdir(parents=True, exist_ok=True)
        (self.root / 'dev').mkdir(parents=True, exist_ok=True)

        self._create_cpu_files()
        self._create_battery_files()
        self._create_backlight_files()
        self._create_platform_profile_files()
        self._create_dmi_files()
        self._create_keyboard_backlight_files()
        self._create_pci_device_files()
        self._create_proc_files()
        self._create_dev_files()

        self.logger.info("Mock filesystem created successfully")

    def _create_cpu_files(self):
        """Create CPU-related files."""
        cpu_base = self.root / 'sys' / 'devices' / 'system' / 'cpu'
        cpu_base.mkdir(parents=True, exist_ok=True)

        # System-wide CPU files
        self._write_file(cpu_base / 'possible', self.profile['cpu']['possible'])
        self._write_file(cpu_base / 'present', self.profile['cpu']['present'])
        self._update_cpu_online_files()

        # Create policy directories first (real kernel structure)
        cpufreq_base = cpu_base / 'cpufreq'
        cpufreq_base.mkdir(parents=True, exist_ok=True)

        for cpu in self.profile['cpu']['cpus']:
            cpu_id = cpu['id']

            # Create policyN directory with actual cpufreq files
            if cpu['online'] and 'cpufreq' in cpu:
                policy_path = cpufreq_base / f"policy{cpu_id}"
                policy_path.mkdir(parents=True, exist_ok=True)

                # Create cpufreq files in policy directory
                for key, value in cpu['cpufreq'].items():
                    self._write_file(policy_path / key, value)

                # Add policy-specific files
                self._write_file(policy_path / 'affected_cpus', str(cpu_id))
                self._write_file(policy_path / 'related_cpus', str(cpu_id))

        # Now create per-CPU directories
        for cpu in self.profile['cpu']['cpus']:
            cpu_id = cpu['id']
            cpu_path = cpu_base / f"cpu{cpu_id}"
            cpu_path.mkdir(parents=True, exist_ok=True)

            # CPU online file (cpu0 typically doesn't have this)
            if cpu_id > 0:
                self._write_file(cpu_path / 'online', '1' if cpu['online'] else '0')

            # Create symlink to policy directory (real kernel structure)
            if cpu['online'] and 'cpufreq' in cpu:
                cpufreq_symlink = cpu_path / 'cpufreq'
                # Remove if exists (might be directory from old mock)
                if cpufreq_symlink.exists() or cpufreq_symlink.is_symlink():
                    if cpufreq_symlink.is_dir() and not cpufreq_symlink.is_symlink():
                        import shutil
                        shutil.rmtree(cpufreq_symlink)
                    else:
                        cpufreq_symlink.unlink()
                # Create symlink to ../cpufreq/policyN
                cpufreq_symlink.symlink_to(f"../cpufreq/policy{cpu_id}")

            # Topology files (always present)
            if 'topology' in cpu:
                topo_path = cpu_path / 'topology'
                topo_path.mkdir(parents=True, exist_ok=True)
                for key, value in cpu['topology'].items():
                    self._write_file(topo_path / key, value)

        # Intel pstate files
        if 'intel_pstate' in self.profile['cpu']:
            pstate_path = cpu_base / 'intel_pstate'
            pstate_path.mkdir(parents=True, exist_ok=True)
            for key, value in self.profile['cpu']['intel_pstate'].items():
                self._write_file(pstate_path / key, value)

    def _update_cpu_online_files(self, reactive_engine=None):
        """Update /sys/devices/system/cpu/online and offline files."""
        cpu_base = self.root / 'sys' / 'devices' / 'system' / 'cpu'

        online_cpus = self.state['cpu_online']
        all_cpus = list(range(self.profile['cpu']['count']))
        offline_cpus = [cpu for cpu in all_cpus if cpu not in online_cpus]

        online_str = CPUListManager.format_cpu_list(online_cpus)
        offline_str = CPUListManager.format_cpu_list(offline_cpus)

        online_path = cpu_base / 'online'
        offline_path = cpu_base / 'offline'

        if reactive_engine:
            reactive_engine.mark_internal_write(online_path)
            reactive_engine.mark_internal_write(offline_path)

        self._write_file(online_path, online_str)
        self._write_file(offline_path, offline_str)

        self.logger.info(f"Updated CPU lists: online={online_str}, offline={offline_str}")

    def _create_battery_files(self):
        """Create battery/power supply files."""
        if 'battery' not in self.profile:
            return

        for bat_name, bat_data in self.profile['battery'].items():
            bat_path = self.root / 'sys' / 'class' / 'power_supply' / bat_name
            bat_path.mkdir(parents=True, exist_ok=True)

            for key, value in bat_data.items():
                self._write_file(bat_path / key, value)

    def _create_backlight_files(self):
        """Create backlight files."""
        if 'backlight' not in self.profile:
            return

        for bl_name, bl_data in self.profile['backlight'].items():
            bl_path = self.root / 'sys' / 'class' / 'backlight' / bl_name
            bl_path.mkdir(parents=True, exist_ok=True)

            for key, value in bl_data.items():
                self._write_file(bl_path / key, value)

    def _create_platform_profile_files(self):
        """Create platform profile files."""
        if 'platform_profile' not in self.profile:
            return

        pp = self.profile['platform_profile']
        pp_path_str = pp.get('path', '/sys/firmware/acpi/platform_profile')
        pp_path = self.root / pp_path_str.lstrip('/')
        pp_path.parent.mkdir(parents=True, exist_ok=True)

        self._write_file(pp_path, pp['current'])
        self._write_file(Path(str(pp_path) + '_choices'), pp['choices'])

    def _create_dmi_files(self):
        """Create DMI/BIOS info files."""
        if 'dmi' not in self.profile:
            return

        dmi_path = self.root / 'sys' / 'class' / 'dmi' / 'id'
        dmi_path.mkdir(parents=True, exist_ok=True)

        for key, value in self.profile['dmi'].items():
            self._write_file(dmi_path / key, value)

    def _create_keyboard_backlight_files(self):
        """Create keyboard backlight LED files."""
        if 'keyboard_backlight' not in self.profile:
            return

        kb_config = self.profile['keyboard_backlight']
        platform_path = kb_config.get('platform_path', 'tuxedo_keyboard')

        # Create platform device path
        platform_base = self.root / 'sys' / 'devices' / 'platform' / platform_path / 'leds'
        platform_base.mkdir(parents=True, exist_ok=True)

        # Create LED files
        if 'leds' in kb_config:
            for led_name, led_data in kb_config['leds'].items():
                led_path = platform_base / led_name
                led_path.mkdir(parents=True, exist_ok=True)

                for key, value in led_data.items():
                    self._write_file(led_path / key, value)

    def _create_pci_device_files(self):
        """Create PCI device files."""
        if 'pci_devices' not in self.profile:
            return

        pci_base = self.root / 'sys' / 'bus' / 'pci' / 'devices'
        pci_base.mkdir(parents=True, exist_ok=True)

        for device in self.profile['pci_devices']:
            device_addr = device['address']
            device_path = pci_base / device_addr
            device_path.mkdir(parents=True, exist_ok=True)

            # Create vendor file
            vendor_id = device.get('vendor_id', '0x0000')
            self._write_file(device_path / 'vendor', vendor_id)

            # Create uevent file
            vendor_hex = vendor_id.replace('0x', '').upper()
            device_hex = device.get('device_id', '0000').upper()
            pci_id = f"{vendor_hex}:{device_hex}"

            uevent_lines = []
            if 'driver' in device:
                uevent_lines.append(f"DRIVER={device['driver']}")
            if 'pci_class' in device:
                uevent_lines.append(f"PCI_CLASS={device['pci_class']}")
            uevent_lines.append(f"PCI_ID={pci_id}")
            if 'subsys_id' in device:
                uevent_lines.append(f"PCI_SUBSYS_ID={device['subsys_id']}")
            uevent_lines.append(f"PCI_SLOT_NAME={device_addr}")

            # Build MODALIAS
            vendor_padded = vendor_hex.zfill(8)
            device_padded = device_hex.zfill(8)
            pci_class = device.get('pci_class', '000000')
            subsys_parts = device.get('subsys_id', '0000:0000').split(':')
            subsys_vendor = subsys_parts[0].zfill(8) if len(subsys_parts) > 0 else '00000000'
            subsys_device = subsys_parts[1].zfill(8) if len(subsys_parts) > 1 else '00000000'

            modalias = f"pci:v{vendor_padded}d{device_padded}sv{subsys_vendor}sd{subsys_device}bc{pci_class[:2]}sc{pci_class[2:4]}i{pci_class[4:] if len(pci_class) > 4 else '00'}"
            uevent_lines.append(f"MODALIAS={modalias}")

            self._write_file(device_path / 'uevent', '\n'.join(uevent_lines))

            # Create DRM subdirectory for GPUs
            if 'drm_cards' in device and device['drm_cards']:
                drm_path = device_path / 'drm'
                drm_path.mkdir(parents=True, exist_ok=True)

                for card_name in device['drm_cards']:
                    card_path = drm_path / card_name
                    card_path.mkdir(parents=True, exist_ok=True)

                    # Create device symlink pointing back to PCI device
                    device_symlink = card_path / 'device'
                    if not device_symlink.exists():
                        device_symlink.symlink_to(f"../../../{device_addr}")

    def _create_proc_files(self):
        """Create /proc files."""
        if 'proc' not in self.profile:
            return

        proc_path = self.root / 'proc'

        for key, value in self.profile['proc'].items():
            if key == 'cpuinfo' and isinstance(value, dict):
                # Format JSON cpuinfo to text format
                cpuinfo_text = self._format_cpuinfo(value)
                self._write_file(proc_path / key, cpuinfo_text)
            else:
                self._write_file(proc_path / key, value)

    def _format_cpuinfo(self, cpuinfo_data: Dict[str, Any]) -> str:
        """Format cpuinfo JSON data to /proc/cpuinfo text format."""
        # Map JSON keys to /proc/cpuinfo keys (handling underscores vs spaces)
        key_mapping = {
            'cpu_family': 'cpu family',
            'cpu_mhz': 'cpu MHz',
            'cache_size': 'cache size',
            'physical_id': 'physical id',
            'core_id': 'core id',
            'cpu_cores': 'cpu cores',
            'initial_apicid': 'initial apicid',
            'fpu_exception': 'fpu_exception',
            'cpuid_level': 'cpuid level',
            'clflush_size': 'clflush size',
            'cache_alignment': 'cache_alignment',
            'address_sizes': 'address sizes',
            'power_management': 'power management'
        }

        # Generate one entry per CPU
        cpu_count = self.profile['cpu']['count']
        entries = []

        for cpu_id in range(cpu_count):
            entry_lines = []
            entry_lines.append(f"processor\t: {cpu_id}")

            for json_key, json_value in cpuinfo_data.items():
                if json_key in ['siblings', 'cpu_cores', 'physical_id']:
                    # These might need per-CPU values, but for now use template value
                    pass

                # Map key to /proc/cpuinfo format
                proc_key = key_mapping.get(json_key, json_key.replace('_', ' '))

                # Determine tab alignment (fields with short names get double tab)
                if len(proc_key) < 8:
                    tabs = '\t\t'
                else:
                    tabs = '\t'

                entry_lines.append(f"{proc_key}{tabs}: {json_value}")

            # Add per-CPU values
            cpu_data = self.profile['cpu']['cpus'][cpu_id] if cpu_id < len(self.profile['cpu']['cpus']) else {}
            if 'topology' in cpu_data:
                core_id = cpu_data['topology'].get('core_id', cpu_id)
                entry_lines.insert(1 + len(cpuinfo_data) - 2, f"core id\t\t: {core_id}")
                entry_lines.insert(1 + len(cpuinfo_data) - 1, f"apicid\t\t: {cpu_id}")
                entry_lines.insert(1 + len(cpuinfo_data), f"initial apicid\t: {cpu_id}")

            entries.append('\n'.join(entry_lines))

        return '\n\n'.join(entries) + '\n'

    def _create_dev_files(self):
        """Create /dev files."""
        if 'dev' not in self.profile:
            return

        dev_path = self.root / 'dev'

        for key, value in self.profile['dev'].items():
            if value is True:
                # Create empty device file
                self._write_file(dev_path / key, '')

    def _write_file(self, path: Path, content: str):
        """Write content to a file, ensuring it ends with a newline."""
        path.parent.mkdir(parents=True, exist_ok=True)
        content_str = str(content)
        if not content_str.endswith('\n'):
            content_str += '\n'
        with open(path, 'w') as f:
            f.write(content_str)

    def _read_file(self, path: Path) -> str:
        """Read content from a file."""
        with open(path, 'r') as f:
            return f.read().strip()


class ReactiveEngine:
    """Handles reactive behaviors when files are written."""

    def __init__(self, filesystem: MockFilesystem):
        self.fs = filesystem
        self.logger = logging.getLogger(__name__)
        self._suppress_reactions = False
        self._internal_write_paths: Set[str] = set()

    @contextlib.contextmanager
    def suppress_reactions(self):
        """Context manager to temporarily suppress reactions during internal writes."""
        old_value = self._suppress_reactions
        self._suppress_reactions = True
        try:
            yield
        finally:
            self._suppress_reactions = old_value
            # Clear internal write paths after a short delay to handle async watchdog events
            # Keep them for a bit in case events are still being processed
            import threading
            def clear_paths():
                import time
                time.sleep(0.1)  # 100ms delay
                self._internal_write_paths.clear()
            threading.Thread(target=clear_paths, daemon=True).start()

    def mark_internal_write(self, path: Path):
        """Mark a path as an internal write to suppress reactions."""
        self._internal_write_paths.add(str(path))

    def handle_write(self, file_path: Path, new_value: str):
        """Handle a write to a file and perform reactive behaviors."""
        rel_path = file_path.relative_to(self.fs.root)
        path_str = str(rel_path)

        self.logger.info(f"WRITE: {path_str} = {new_value.strip()}")

        # CPU online/offline
        if path_str.startswith('sys/devices/system/cpu/cpu') and path_str.endswith('/online'):
            self._handle_cpu_online(file_path, new_value)

        # CPU frequency changes
        elif '/cpufreq/' in path_str:
            self._handle_cpufreq_write(file_path, new_value)

        # Backlight brightness
        elif '/backlight/' in path_str and path_str.endswith('/brightness'):
            self._handle_backlight_write(file_path, new_value)

    def _handle_cpu_online(self, file_path: Path, new_value: str):
        """Handle CPU online/offline write."""
        # Extract CPU ID from path (e.g., cpu2)
        parts = file_path.parts
        cpu_part = [p for p in parts if p.startswith('cpu') and p[3:].isdigit()][0]
        cpu_id = int(cpu_part[3:])

        is_online = new_value.strip() == '1'

        self.logger.info(f"REACTION: CPU{cpu_id} {'online' if is_online else 'offline'}")

        # Update state
        if is_online:
            if cpu_id not in self.fs.state['cpu_online']:
                self.fs.state['cpu_online'].append(cpu_id)
                self.fs.state['cpu_online'].sort()
        else:
            if cpu_id in self.fs.state['cpu_online']:
                self.fs.state['cpu_online'].remove(cpu_id)

        # Update system-wide online/offline files (suppress reactions to internal writes)
        with self.suppress_reactions():
            self.fs._update_cpu_online_files(reactive_engine=self)

        # Handle cpufreq policy directory and symlink
        cpu_path = file_path.parent
        cpufreq_symlink = cpu_path / 'cpufreq'
        cpu_base = self.fs.root / 'sys' / 'devices' / 'system' / 'cpu'
        policy_path = cpu_base / 'cpufreq' / f"policy{cpu_id}"

        if is_online:
            # Restore policy directory and symlink if they don't exist
            if not policy_path.exists():
                self.logger.info(f"REACTION: Restoring {policy_path.relative_to(self.fs.root)}")
                cpu_data = self.fs.state['cpu_data'][cpu_id]

                # Create policy directory with cpufreq files (suppress reactions)
                with self.suppress_reactions():
                    policy_path.mkdir(parents=True, exist_ok=True)
                    for key, value in cpu_data['cpufreq'].items():
                        file_path = policy_path / key
                        self.mark_internal_write(file_path)
                        self.fs._write_file(file_path, value)

                    # Add policy-specific files
                    affected_path = policy_path / 'affected_cpus'
                    related_path = policy_path / 'related_cpus'
                    self.mark_internal_write(affected_path)
                    self.mark_internal_write(related_path)
                    self.fs._write_file(affected_path, str(cpu_id))
                    self.fs._write_file(related_path, str(cpu_id))

                    # Create symlink
                    if not cpufreq_symlink.exists():
                        cpufreq_symlink.symlink_to(f"../cpufreq/policy{cpu_id}")
        else:
            # Remove policy directory and symlink
            if cpufreq_symlink.exists() or cpufreq_symlink.is_symlink():
                self.logger.info(f"REACTION: Removing {cpufreq_symlink.relative_to(self.fs.root)}")
                cpufreq_symlink.unlink()

            if policy_path.exists():
                self.logger.info(f"REACTION: Removing {policy_path.relative_to(self.fs.root)}")
                import shutil
                shutil.rmtree(policy_path)

    def _handle_cpufreq_write(self, file_path: Path, new_value: str):
        """Handle CPU frequency-related writes."""
        filename = file_path.name

        # Determine if this is a policy directory write or a CPU-specific write
        # Real kernel structure: /sys/devices/system/cpu/cpufreq/policyN/file
        # We need to extract the CPU ID from the policyN directory name
        parent_dir = file_path.parent.name

        cpu_id = None
        cpufreq_path = None

        if parent_dir.startswith('policy') and parent_dir[6:].isdigit():
            # This is a policy directory write (e.g., .../cpufreq/policy5/file)
            cpu_id = int(parent_dir[6:])
            cpufreq_path = file_path.parent
        elif parent_dir == 'cpufreq':
            # This might be a symlink-based write (e.g., .../cpu5/cpufreq/file)
            # or a global cpufreq file
            grandparent = file_path.parent.parent.name
            if grandparent.startswith('cpu') and grandparent[3:].isdigit():
                cpu_id = int(grandparent[3:])
                cpufreq_path = file_path.parent

        if cpu_id is None or cpufreq_path is None:
            # Global cpufreq file (like boost in /sys/devices/system/cpu/cpufreq/boost)
            self.logger.info(f"REACTION: Updated global {filename}")
            return

        # Update current frequency based on governor and limits
        if filename in ['scaling_governor', 'scaling_max_freq', 'scaling_min_freq', 'scaling_setspeed']:
            self._update_cpu_cur_freq(cpufreq_path, cpu_id)

    def _update_cpu_cur_freq(self, cpufreq_path: Path, cpu_id: int):
        """Update scaling_cur_freq and cpuinfo_cur_freq based on governor and limits."""
        try:
            governor = self.fs._read_file(cpufreq_path / 'scaling_governor')
            min_freq = int(self.fs._read_file(cpufreq_path / 'scaling_min_freq'))
            max_freq = int(self.fs._read_file(cpufreq_path / 'scaling_max_freq'))

            # Determine new frequency
            if governor == 'userspace':
                try:
                    setspeed = self.fs._read_file(cpufreq_path / 'scaling_setspeed')
                    if setspeed != '<unsupported>':
                        new_freq = int(setspeed)
                    else:
                        new_freq = min_freq
                except:
                    new_freq = min_freq
            elif governor == 'performance':
                new_freq = max_freq
            elif governor == 'powersave':
                new_freq = min_freq
            else:
                # For other governors, use a middle value
                new_freq = (min_freq + max_freq) // 2

            # Clamp to limits
            new_freq = max(min_freq, min(max_freq, new_freq))

            # Update files (suppress reactions to internal writes)
            with self.suppress_reactions():
                scaling_cur_path = cpufreq_path / 'scaling_cur_freq'
                cpuinfo_cur_path = cpufreq_path / 'cpuinfo_cur_freq'
                self.mark_internal_write(scaling_cur_path)
                self.mark_internal_write(cpuinfo_cur_path)
                self.fs._write_file(scaling_cur_path, str(new_freq))
                self.fs._write_file(cpuinfo_cur_path, str(new_freq))

            self.logger.info(f"REACTION: CPU{cpu_id} frequency updated to {new_freq} kHz")

        except Exception as e:
            self.logger.warning(f"Failed to update CPU{cpu_id} frequency: {e}")

    def _handle_backlight_write(self, file_path: Path, new_value: str):
        """Handle backlight brightness write."""
        backlight_path = file_path.parent
        actual_brightness_path = backlight_path / 'actual_brightness'

        # Update actual_brightness to match brightness (suppress reactions)
        with self.suppress_reactions():
            self.mark_internal_write(actual_brightness_path)
            self.fs._write_file(actual_brightness_path, new_value)

        self.logger.info(f"REACTION: Updated actual_brightness to {new_value.strip()}")


class FileChangeHandler(FileSystemEventHandler):
    """Watches for file modifications and triggers reactive behaviors."""

    def __init__(self, reactive_engine: ReactiveEngine, mock_root: Path):
        self.engine = reactive_engine
        self.mock_root = mock_root
        self.logger = logging.getLogger(__name__)
        self._processing: Set[str] = set()

    def on_modified(self, event):
        """Handle file modification events."""
        if event.is_directory:
            return

        file_path = Path(event.src_path)

        # Avoid processing our own writes
        if str(file_path) in self._processing:
            return

        # Skip if this is an internal write (path-based check for async events)
        if str(file_path) in self.engine._internal_write_paths:
            return

        # Skip if reactions are currently being suppressed (belt and suspenders)
        if self.engine._suppress_reactions:
            return

        # Only process files under mock root
        try:
            if not file_path.is_relative_to(self.mock_root):
                return
        except:
            return

        # Read new value
        try:
            with open(file_path, 'r') as f:
                new_value = f.read()

            self._processing.add(str(file_path))
            self.engine.handle_write(file_path, new_value)
            self._processing.discard(str(file_path))

        except Exception as e:
            self.logger.error(f"Error handling write to {file_path}: {e}")
            self._processing.discard(str(file_path))


def load_profile(profile_path: Path) -> Dict[str, Any]:
    """Load and validate profile JSON."""
    with open(profile_path, 'r') as f:
        profile = json.load(f)

    # Basic validation
    required_keys = ['cpu']
    for key in required_keys:
        if key not in profile:
            raise ValueError(f"Profile missing required key: {key}")

    return profile


def setup_logging(log_file: Path):
    """Setup logging to console and file with timestamps."""
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    # Console handler with timestamps
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)

    # File handler with timestamps
    file_handler = logging.FileHandler(log_file)
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)


def main():
    parser = argparse.ArgumentParser(
        description='TCC Mock Filesystem - Simulate system files for TCC testing'
    )
    parser.add_argument(
        '--profile',
        type=Path,
        required=True,
        help='Path to profile JSON file'
    )
    parser.add_argument(
        '--root',
        type=Path,
        required=True,
        help='Root directory for mock filesystem'
    )
    parser.add_argument(
        '--log',
        type=Path,
        default=Path('mock-fs.log'),
        help='Log file path (default: mock-fs.log)'
    )
    parser.add_argument(
        '--oneshot',
        action='store_true',
        help='Create filesystem and exit without watching for changes'
    )

    args = parser.parse_args()

    # Setup logging
    setup_logging(args.log)
    logger = logging.getLogger(__name__)

    try:
        # Load profile
        logger.info(f"Loading profile from {args.profile}")
        profile = load_profile(args.profile)

        # Check if root directory exists and is not empty
        if args.root.exists():
            if any(args.root.iterdir()):
                logger.error(f"Root directory {args.root} already exists and is not empty!")
                logger.error("Please remove it first or choose a different location.")
                logger.error(f"To clean up: rm -rf {args.root}")
                return 1
            else:
                logger.info(f"Root directory {args.root} exists but is empty, proceeding...")

        # Create mock filesystem
        logger.info(f"Creating mock filesystem at {args.root}")
        mock_fs = MockFilesystem(args.root, profile)
        mock_fs.create_filesystem()

        logger.info(f"To use with TCC, set environment variables:")
        logger.info(f"  export TCC_SYS_BASE={args.root}/sys")
        logger.info(f"  export TCC_PROC_BASE={args.root}/proc")
        logger.info(f"  export TCC_DEV_BASE={args.root}/dev")

        # Exit early if oneshot mode
        if args.oneshot:
            logger.info("Oneshot mode: filesystem created, exiting")
            return 0

        # Setup reactive engine
        reactive_engine = ReactiveEngine(mock_fs)

        # Setup file watcher
        event_handler = FileChangeHandler(reactive_engine, args.root)
        observer = Observer()
        observer.schedule(event_handler, str(args.root), recursive=True)
        observer.start()

        logger.info("Mock filesystem ready. Watching for file changes...")
        logger.info("Press Ctrl+C to stop")

        # Keep running
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Stopping...")
            observer.stop()

        observer.join()
        logger.info("Mock filesystem stopped")

    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        return 1

    return 0


if __name__ == '__main__':
    sys.exit(main())
