#!/usr/bin/env python3
"""Unit tests for TCC Mock Filesystem Tool"""

import json
import pytest
import shutil
import tempfile
from pathlib import Path
from tcc_mock_fs import (
    CPUListManager,
    MockFilesystem,
    ReactiveEngine,
    load_profile
)


class TestCPUListManager:
    """Test CPU list formatting and parsing."""

    def test_format_single_cpu(self):
        assert CPUListManager.format_cpu_list([0]) == "0"

    def test_format_consecutive_cpus(self):
        assert CPUListManager.format_cpu_list([0, 1, 2, 3]) == "0-3"

    def test_format_mixed_ranges(self):
        assert CPUListManager.format_cpu_list([0, 1, 2, 5, 6, 8]) == "0-2,5-6,8"

    def test_format_empty_list(self):
        assert CPUListManager.format_cpu_list([]) == ""

    def test_format_unordered_input(self):
        assert CPUListManager.format_cpu_list([5, 0, 2, 1, 6]) == "0-2,5-6"

    def test_parse_single_cpu(self):
        assert CPUListManager.parse_cpu_list("0") == [0]

    def test_parse_range(self):
        assert CPUListManager.parse_cpu_list("0-3") == [0, 1, 2, 3]

    def test_parse_mixed_ranges(self):
        assert CPUListManager.parse_cpu_list("0-2,5-6,8") == [0, 1, 2, 5, 6, 8]

    def test_parse_empty_string(self):
        assert CPUListManager.parse_cpu_list("") == []

    def test_roundtrip(self):
        """Test format -> parse -> format gives same result."""
        original = [0, 1, 2, 5, 6, 7, 10]
        formatted = CPUListManager.format_cpu_list(original)
        parsed = CPUListManager.parse_cpu_list(formatted)
        reformatted = CPUListManager.format_cpu_list(parsed)
        assert formatted == reformatted
        assert parsed == original


class TestProfileLoading:
    """Test profile loading and validation."""

    @pytest.fixture
    def temp_profile(self, tmp_path):
        """Create a temporary profile file."""
        profile = {
            "cpu": {
                "count": 4,
                "possible": "0-3",
                "present": "0-3",
                "online": [0, 1, 2, 3],
                "cpus": [
                    {
                        "id": 0,
                        "online": True,
                        "cpufreq": {
                            "cpuinfo_min_freq": "400000",
                            "cpuinfo_max_freq": "4000000",
                            "scaling_min_freq": "400000",
                            "scaling_max_freq": "4000000",
                            "scaling_cur_freq": "2000000",
                            "cpuinfo_cur_freq": "2000000",
                            "scaling_governor": "powersave",
                            "scaling_available_governors": "performance powersave",
                            "scaling_available_frequencies": "",
                            "energy_performance_preference": "balance_performance",
                            "energy_performance_available_preferences": "default performance balance_performance balance_power power",
                            "scaling_setspeed": "<unsupported>"
                        }
                    }
                ]
            }
        }

        profile_path = tmp_path / "test-profile.json"
        with open(profile_path, 'w') as f:
            json.dump(profile, f)

        return profile_path

    def test_load_valid_profile(self, temp_profile):
        """Test loading a valid profile."""
        profile = load_profile(temp_profile)
        assert 'cpu' in profile
        assert profile['cpu']['count'] == 4

    def test_load_missing_cpu_key(self, tmp_path):
        """Test loading profile missing required 'cpu' key."""
        profile_path = tmp_path / "invalid-profile.json"
        with open(profile_path, 'w') as f:
            json.dump({}, f)

        with pytest.raises(ValueError, match="missing required key"):
            load_profile(profile_path)

    def test_load_nonexistent_file(self):
        """Test loading non-existent profile file."""
        with pytest.raises(FileNotFoundError):
            load_profile(Path("/nonexistent/profile.json"))


class TestMockFilesystem:
    """Test mock filesystem creation."""

    @pytest.fixture
    def simple_profile(self):
        """Create a simple test profile."""
        return {
            "cpu": {
                "count": 2,
                "possible": "0-1",
                "present": "0-1",
                "online": [0, 1],
                "cpus": [
                    {
                        "id": 0,
                        "online": True,
                        "cpufreq": {
                            "cpuinfo_min_freq": "400000",
                            "cpuinfo_max_freq": "4000000",
                            "scaling_min_freq": "400000",
                            "scaling_max_freq": "4000000",
                            "scaling_cur_freq": "2000000",
                            "cpuinfo_cur_freq": "2000000",
                            "scaling_governor": "powersave",
                            "scaling_available_governors": "performance powersave",
                            "scaling_available_frequencies": "",
                            "energy_performance_preference": "balance_performance",
                            "energy_performance_available_preferences": "default performance balance_performance balance_power power",
                            "scaling_setspeed": "<unsupported>"
                        },
                        "topology": {
                            "physical_package_id": "0",
                            "core_id": "0"
                        }
                    },
                    {
                        "id": 1,
                        "online": True,
                        "cpufreq": {
                            "cpuinfo_min_freq": "400000",
                            "cpuinfo_max_freq": "4000000",
                            "scaling_min_freq": "400000",
                            "scaling_max_freq": "4000000",
                            "scaling_cur_freq": "2000000",
                            "cpuinfo_cur_freq": "2000000",
                            "scaling_governor": "powersave",
                            "scaling_available_governors": "performance powersave",
                            "scaling_available_frequencies": "",
                            "energy_performance_preference": "balance_performance",
                            "energy_performance_available_preferences": "default performance balance_performance balance_power power",
                            "scaling_setspeed": "<unsupported>"
                        },
                        "topology": {
                            "physical_package_id": "0",
                            "core_id": "1"
                        }
                    }
                ],
                "cpufreq": {
                    "boost": "1"
                }
            },
            "battery": {
                "BAT0": {
                    "capacity": "85",
                    "status": "Discharging"
                }
            },
            "backlight": {
                "intel_backlight": {
                    "brightness": "500",
                    "max_brightness": "1000",
                    "actual_brightness": "500"
                }
            }
        }

    @pytest.fixture
    def mock_fs(self, tmp_path, simple_profile):
        """Create a MockFilesystem instance."""
        return MockFilesystem(tmp_path, simple_profile)

    def test_filesystem_creation(self, mock_fs):
        """Test basic filesystem structure creation."""
        mock_fs.create_filesystem()

        # Check base directories
        assert (mock_fs.root / 'sys').exists()
        assert (mock_fs.root / 'proc').exists()
        assert (mock_fs.root / 'dev').exists()

        # Check CPU files
        cpu_base = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu'
        assert (cpu_base / 'possible').exists()
        assert (cpu_base / 'present').exists()
        assert (cpu_base / 'online').exists()
        assert (cpu_base / 'offline').exists()

    def test_cpu_files_created(self, mock_fs):
        """Test CPU-specific files are created correctly."""
        mock_fs.create_filesystem()

        cpu0_path = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu0'
        cpu1_path = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu1'

        # CPU0 should not have online file (typically)
        assert not (cpu0_path / 'online').exists()

        # CPU1 should have online file
        assert (cpu1_path / 'online').exists()

        # Both should have cpufreq directories
        assert (cpu0_path / 'cpufreq').exists()
        assert (cpu1_path / 'cpufreq').exists()

        # Check cpufreq files
        assert (cpu0_path / 'cpufreq' / 'scaling_governor').exists()
        assert (cpu0_path / 'cpufreq' / 'scaling_cur_freq').exists()

    def test_topology_files_created(self, mock_fs):
        """Test CPU topology files are created."""
        mock_fs.create_filesystem()

        cpu0_topo = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu0' / 'topology'
        assert (cpu0_topo / 'physical_package_id').exists()
        assert (cpu0_topo / 'core_id').exists()

    def test_battery_files_created(self, mock_fs):
        """Test battery files are created."""
        mock_fs.create_filesystem()

        bat_path = mock_fs.root / 'sys' / 'class' / 'power_supply' / 'BAT0'
        assert (bat_path / 'capacity').exists()
        assert (bat_path / 'status').exists()

        with open(bat_path / 'capacity', 'r') as f:
            assert f.read().strip() == "85"

    def test_backlight_files_created(self, mock_fs):
        """Test backlight files are created."""
        mock_fs.create_filesystem()

        bl_path = mock_fs.root / 'sys' / 'class' / 'backlight' / 'intel_backlight'
        assert (bl_path / 'brightness').exists()
        assert (bl_path / 'max_brightness').exists()
        assert (bl_path / 'actual_brightness').exists()

    def test_cpufreq_policy_structure(self, mock_fs):
        """Test that cpufreq uses policy directories with symlinks."""
        mock_fs.create_filesystem()

        cpu_base = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu'
        cpufreq_base = cpu_base / 'cpufreq'

        # Should have policy directories
        assert (cpufreq_base / 'policy0').exists()
        assert (cpufreq_base / 'policy1').exists()

        # Policy directories should have cpufreq files
        policy0 = cpufreq_base / 'policy0'
        assert (policy0 / 'scaling_governor').exists()
        assert (policy0 / 'affected_cpus').exists()
        assert (policy0 / 'related_cpus').exists()

        # CPU directories should have symlinks to policy directories
        cpu0_cpufreq = cpu_base / 'cpu0' / 'cpufreq'
        assert cpu0_cpufreq.is_symlink()
        assert cpu0_cpufreq.readlink() == Path('../cpufreq/policy0')

        cpu1_cpufreq = cpu_base / 'cpu1' / 'cpufreq'
        assert cpu1_cpufreq.is_symlink()
        assert cpu1_cpufreq.readlink() == Path('../cpufreq/policy1')

        # Files should be accessible through symlinks
        assert (cpu0_cpufreq / 'scaling_governor').exists()

    def test_cpuinfo_json_formatting(self, tmp_path):
        """Test that JSON cpuinfo is formatted correctly to text format."""
        profile = {
            "cpu": {
                "count": 2,
                "possible": "0-1",
                "present": "0-1",
                "online": [0, 1],
                "cpus": [
                    {
                        "id": 0,
                        "online": True,
                        "cpufreq": {"scaling_governor": "powersave"},
                        "topology": {"core_id": "0"}
                    },
                    {
                        "id": 1,
                        "online": True,
                        "cpufreq": {"scaling_governor": "powersave"},
                        "topology": {"core_id": "1"}
                    }
                ]
            },
            "proc": {
                "cpuinfo": {
                    "vendor_id": "GenuineIntel",
                    "model_name": "Test CPU",
                    "cpu_mhz": "2000.000"
                }
            }
        }

        mock_fs = MockFilesystem(tmp_path, profile)
        mock_fs.create_filesystem()

        cpuinfo_path = tmp_path / 'proc' / 'cpuinfo'
        assert cpuinfo_path.exists()

        cpuinfo_text = cpuinfo_path.read_text()

        # Should have 2 processor entries
        assert cpuinfo_text.count('processor\t: ') == 2
        assert 'processor\t: 0' in cpuinfo_text
        assert 'processor\t: 1' in cpuinfo_text

        # Should have formatted fields
        assert 'vendor id\t: GenuineIntel' in cpuinfo_text
        assert 'model name\t: Test CPU' in cpuinfo_text
        assert 'cpu MHz\t\t: 2000.000' in cpuinfo_text

    def test_files_end_with_newline(self, mock_fs):
        """Test that all files end with a newline character."""
        mock_fs.create_filesystem()

        # Check various file types (only those guaranteed to exist in simple_profile)
        files_to_check = [
            mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'online',
            mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'offline',
            mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpufreq' / 'policy0' / 'scaling_governor',
            mock_fs.root / 'sys' / 'class' / 'backlight' / 'intel_backlight' / 'brightness',
            mock_fs.root / 'sys' / 'class' / 'power_supply' / 'BAT0' / 'capacity',
        ]

        for file_path in files_to_check:
            assert file_path.exists(), f"File {file_path} should exist"
            content = file_path.read_text()
            assert content.endswith('\n'), f"File {file_path} should end with newline"
            # Also ensure no double newlines at the end
            assert not content.endswith('\n\n'), f"File {file_path} should not have double newline at end"

    def test_pci_device_structure(self, tmp_path):
        """Test that PCI device files are created correctly."""
        profile = {
            "cpu": {
                "count": 1,
                "possible": "0",
                "present": "0",
                "online": [0],
                "cpus": [{
                    "id": 0,
                    "online": True,
                    "cpufreq": {"scaling_governor": "powersave"}
                }]
            },
            "pci_devices": [
                {
                    "address": "0000:00:02.0",
                    "vendor_id": "0x8086",
                    "device_id": "A7A0",
                    "driver": "i915",
                    "pci_class": "30000",
                    "subsys_id": "1D05:124E",
                    "drm_cards": ["card1"]
                }
            ]
        }

        mock_fs = MockFilesystem(tmp_path, profile)
        mock_fs.create_filesystem()

        pci_base = tmp_path / 'sys' / 'bus' / 'pci' / 'devices'
        device_path = pci_base / '0000:00:02.0'

        # Check device directory exists
        assert device_path.exists()

        # Check vendor file
        vendor_file = device_path / 'vendor'
        assert vendor_file.exists()
        assert vendor_file.read_text().strip() == '0x8086'

        # Check uevent file
        uevent_file = device_path / 'uevent'
        assert uevent_file.exists()
        uevent_content = uevent_file.read_text()
        assert 'DRIVER=i915' in uevent_content
        assert 'PCI_ID=8086:A7A0' in uevent_content
        assert 'PCI_SLOT_NAME=0000:00:02.0' in uevent_content

        # Check DRM structure
        drm_path = device_path / 'drm' / 'card1'
        assert drm_path.exists()

        # Check device symlink
        device_symlink = drm_path / 'device'
        assert device_symlink.is_symlink()
        assert device_symlink.readlink() == Path('../../../0000:00:02.0')

        # Verify symlink works (following it should lead back to device directory)
        assert (drm_path / 'device' / 'uevent').exists()


class TestReactiveBehaviors:
    """Test reactive behaviors when files are written."""

    @pytest.fixture
    def mock_fs_with_engine(self, tmp_path):
        """Create MockFilesystem and ReactiveEngine."""
        profile = {
            "cpu": {
                "count": 4,
                "possible": "0-3",
                "present": "0-3",
                "online": [0, 1, 2, 3],
                "cpus": [
                    {
                        "id": i,
                        "online": True,
                        "cpufreq": {
                            "cpuinfo_min_freq": "400000",
                            "cpuinfo_max_freq": "4000000",
                            "scaling_min_freq": "400000",
                            "scaling_max_freq": "4000000",
                            "scaling_cur_freq": "2000000",
                            "cpuinfo_cur_freq": "2000000",
                            "scaling_governor": "powersave",
                            "scaling_available_governors": "performance powersave",
                            "scaling_available_frequencies": "",
                            "energy_performance_preference": "balance_performance",
                            "energy_performance_available_preferences": "default performance balance_performance balance_power power",
                            "scaling_setspeed": "<unsupported>"
                        }
                    } for i in range(4)
                ],
                "cpufreq": {
                    "boost": "1"
                }
            },
            "backlight": {
                "intel_backlight": {
                    "brightness": "500",
                    "max_brightness": "1000",
                    "actual_brightness": "500"
                }
            }
        }

        mock_fs = MockFilesystem(tmp_path, profile)
        mock_fs.create_filesystem()
        engine = ReactiveEngine(mock_fs)

        return mock_fs, engine

    def test_cpu_offline_removes_cpufreq(self, mock_fs_with_engine):
        """Test that taking a CPU offline removes its cpufreq directory."""
        mock_fs, engine = mock_fs_with_engine

        cpu2_online = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu2' / 'online'
        cpu2_cpufreq = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu2' / 'cpufreq'

        # Verify cpufreq exists initially
        assert cpu2_cpufreq.exists()

        # Take CPU offline
        engine.handle_write(cpu2_online, '0')

        # cpufreq should be removed
        assert not cpu2_cpufreq.exists()

        # online/offline lists should be updated
        online_list = (mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'online').read_text().strip()
        offline_list = (mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'offline').read_text().strip()

        assert '2' not in CPUListManager.parse_cpu_list(online_list)
        assert 2 in CPUListManager.parse_cpu_list(offline_list)

    def test_cpu_online_restores_cpufreq(self, mock_fs_with_engine):
        """Test that bringing a CPU online restores its cpufreq directory."""
        mock_fs, engine = mock_fs_with_engine

        cpu2_online = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu2' / 'online'
        cpu2_cpufreq = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu2' / 'cpufreq'

        # Take CPU offline
        engine.handle_write(cpu2_online, '0')
        assert not cpu2_cpufreq.exists()

        # Bring CPU back online
        engine.handle_write(cpu2_online, '1')

        # cpufreq should be restored
        assert cpu2_cpufreq.exists()
        assert (cpu2_cpufreq / 'scaling_governor').exists()

        # online/offline lists should be updated
        online_list = (mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'online').read_text().strip()
        offline_list = (mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'offline').read_text().strip()

        assert 2 in CPUListManager.parse_cpu_list(online_list)
        assert '2' not in CPUListManager.parse_cpu_list(offline_list) if offline_list else True

    def test_governor_performance_sets_max_freq(self, mock_fs_with_engine):
        """Test that setting governor to performance sets frequency to max."""
        mock_fs, engine = mock_fs_with_engine

        cpufreq_path = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu0' / 'cpufreq'
        governor_file = cpufreq_path / 'scaling_governor'
        cur_freq_file = cpufreq_path / 'scaling_cur_freq'

        # Write performance governor
        with open(governor_file, 'w') as f:
            f.write('performance')

        engine.handle_write(governor_file, 'performance')

        # Check current frequency is at max
        cur_freq = cur_freq_file.read_text().strip()
        assert cur_freq == "4000000"

    def test_governor_powersave_sets_min_freq(self, mock_fs_with_engine):
        """Test that setting governor to powersave sets frequency to min."""
        mock_fs, engine = mock_fs_with_engine

        cpufreq_path = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu0' / 'cpufreq'
        governor_file = cpufreq_path / 'scaling_governor'
        cur_freq_file = cpufreq_path / 'scaling_cur_freq'

        # Write powersave governor
        with open(governor_file, 'w') as f:
            f.write('powersave')

        engine.handle_write(governor_file, 'powersave')

        # Check current frequency is at min
        cur_freq = cur_freq_file.read_text().strip()
        assert cur_freq == "400000"

    def test_scaling_max_freq_limits_current_freq(self, mock_fs_with_engine):
        """Test that changing scaling_max_freq updates current frequency."""
        mock_fs, engine = mock_fs_with_engine

        cpufreq_path = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu0' / 'cpufreq'
        max_freq_file = cpufreq_path / 'scaling_max_freq'
        cur_freq_file = cpufreq_path / 'scaling_cur_freq'

        # Set governor to performance first (should go to max)
        with open(cpufreq_path / 'scaling_governor', 'w') as f:
            f.write('performance')
        engine.handle_write(cpufreq_path / 'scaling_governor', 'performance')

        # Lower max frequency
        with open(max_freq_file, 'w') as f:
            f.write('2000000')

        engine.handle_write(max_freq_file, '2000000')

        # Current frequency should be clamped to new max
        cur_freq = cur_freq_file.read_text().strip()
        assert int(cur_freq) <= 2000000

    def test_backlight_updates_actual_brightness(self, mock_fs_with_engine):
        """Test that changing brightness updates actual_brightness."""
        mock_fs, engine = mock_fs_with_engine

        bl_path = mock_fs.root / 'sys' / 'class' / 'backlight' / 'intel_backlight'
        brightness_file = bl_path / 'brightness'
        actual_brightness_file = bl_path / 'actual_brightness'

        # Change brightness
        with open(brightness_file, 'w') as f:
            f.write('750')

        engine.handle_write(brightness_file, '750')

        # Check actual_brightness is updated
        actual_brightness = actual_brightness_file.read_text().strip()
        assert actual_brightness == "750"

    def test_multiple_cpus_offline(self, mock_fs_with_engine):
        """Test taking multiple CPUs offline updates lists correctly."""
        mock_fs, engine = mock_fs_with_engine

        # Take CPU 1 and 3 offline
        for cpu_id in [1, 3]:
            cpu_online = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / f'cpu{cpu_id}' / 'online'
            engine.handle_write(cpu_online, '0')

        online_list = (mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'online').read_text().strip()
        offline_list = (mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'offline').read_text().strip()

        online_cpus = CPUListManager.parse_cpu_list(online_list)
        offline_cpus = CPUListManager.parse_cpu_list(offline_list)

        assert sorted(online_cpus) == [0, 2]
        assert sorted(offline_cpus) == [1, 3]

    def test_internal_writes_dont_trigger_reactions(self, mock_fs_with_engine):
        """Test that internal writes during reactions don't trigger additional reactions."""
        mock_fs, engine = mock_fs_with_engine

        # Track handle_write calls
        original_handle_write = engine.handle_write
        handle_write_count = {'count': 0}

        def counting_handle_write(file_path, new_value):
            handle_write_count['count'] += 1
            return original_handle_write(file_path, new_value)

        engine.handle_write = counting_handle_write

        # Take CPU 2 offline - this will trigger internal writes to:
        # - online/offline files
        # - removal of cpufreq files
        cpu2_online = mock_fs.root / 'sys' / 'devices' / 'system' / 'cpu' / 'cpu2' / 'online'
        engine.handle_write(cpu2_online, '0')

        # Should only be called once (the explicit call above)
        # Internal writes should not trigger additional handle_write calls
        assert handle_write_count['count'] == 1

    def test_suppress_reactions_context_manager(self, mock_fs_with_engine):
        """Test that suppress_reactions context manager works correctly."""
        mock_fs, engine = mock_fs_with_engine

        # Initially not suppressed
        assert engine._suppress_reactions is False

        # Inside context, should be suppressed
        with engine.suppress_reactions():
            assert engine._suppress_reactions is True

            # Nested context should also work
            with engine.suppress_reactions():
                assert engine._suppress_reactions is True

            assert engine._suppress_reactions is True

        # After context, should be restored
        assert engine._suppress_reactions is False


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
