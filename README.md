# TCC Mock Filesystem

A Python tool to simulate Linux system files for testing TUXEDO Control Center (TCC) without requiring actual hardware access.

## Features

- Creates mock `/sys`, `/proc`, and `/dev` filesystem structures
- Loads system configuration from JSON profiles
- Monitors file writes and simulates kernel-like reactive behaviors:
  - CPU online/offline state management
  - CPU frequency scaling simulation
  - Display backlight synchronization
  - And more...
- Logs all writes and reactions to console and file

## Requirements

- Python 3.7+
- `watchdog` - File system event monitoring
- `pytest` - For running unit tests

Install dependencies:
```bash
pip install -r requirements.txt
```

## Quick Start

1. **Create or edit a profile**

   See `profile-example.json` for a complete example. The profile defines your mock hardware configuration (CPU count, frequencies, battery state, etc.).

2. **Run the mock filesystem**

   ```bash
   ./tcc_mock_fs.py --profile profile-example.json --root /tmp/tcc-mock
   ```

3. **Use with TCC**

   In another terminal, set environment variables to point TCC to the mock filesystem:

   ```bash
   export TCC_SYS_BASE=/tmp/tcc-mock/sys
   export TCC_PROC_BASE=/tmp/tcc-mock/proc
   export TCC_DEV_BASE=/tmp/tcc-mock/dev

   # Run TCC (development mode)
   cd /path/to/tuxedo-control-center
   npm run start-watch
   ```

## Usage

```
./tcc_mock_fs.py --profile <path> --root <path> [--log <path>] [--oneshot]

Arguments:
  --profile PATH    Path to profile JSON file (required)
  --root PATH       Root directory for mock filesystem (required)
  --log PATH        Log file path (default: mock-fs.log)
  --oneshot         Create filesystem and exit without watching for changes
```

### Example

```bash
# Create mock filesystem and watch for changes (default mode)
./tcc_mock_fs.py --profile profile-example.json --root /tmp/tcc-mock --log tcc-mock.log

# Or create filesystem and exit immediately (oneshot mode)
./tcc_mock_fs.py --profile profile-example.json --root /tmp/tcc-mock --oneshot

# In another terminal, test with TCC
export TCC_SYS_BASE=/tmp/tcc-mock/sys
export TCC_PROC_BASE=/tmp/tcc-mock/proc
export TCC_DEV_BASE=/tmp/tcc-mock/dev

cd ~/dev/tcc/tuxedo-control-center
npm run start-watch
```

The tool will output logs like:
```
[INFO] Loading profile from profile-example.json
[INFO] Creating mock filesystem at /tmp/tcc-mock
[INFO] Creating mock filesystem structure...
[INFO] Mock filesystem created successfully
[INFO] Mock filesystem ready. Watching for file changes...
[INFO] WRITE: sys/devices/system/cpu/cpu2/online = 0
[INFO] REACTION: CPU2 offline
[INFO] REACTION: Removing sys/devices/system/cpu/cpu2/cpufreq
[INFO] Updated CPU lists: online=0-1,3-7, offline=2
```

## Profile Format

The profile JSON defines your mock hardware. Key sections:

### CPU Configuration

```json
{
  "cpu": {
    "count": 8,
    "possible": "0-7",
    "present": "0-7",
    "online": [0, 1, 2, 3, 4, 5, 6, 7],
    "cpus": [
      {
        "id": 0,
        "online": true,
        "cpufreq": {
          "cpuinfo_min_freq": "400000",
          "cpuinfo_max_freq": "4500000",
          "scaling_governor": "powersave",
          ...
        },
        "topology": {
          "physical_package_id": "0",
          "core_id": "0"
        }
      }
    ],
    "cpufreq": {
      "boost": "1"
    },
    "intel_pstate": {
      "no_turbo": "0",
      "status": "active"
    }
  }
}
```

### Battery Configuration

```json
{
  "battery": {
    "BAT0": {
      "capacity": "85",
      "status": "Discharging",
      "charge_full": "5000000",
      "charge_now": "4250000",
      "charge_control_end_threshold": "100"
    }
  }
}
```

### PCI Devices Configuration

```json
{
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
```

**Fields:**
- `address` - PCI device address (required)
- `vendor_id` - PCI vendor ID in 0x format (required)
- `device_id` - PCI device ID in hex (required)
- `driver` - Kernel driver name (optional)
- `pci_class` - PCI device class (optional)
- `subsys_id` - PCI subsystem ID in VENDOR:DEVICE format (optional)
- `drm_cards` - List of DRM card names for GPUs (optional)

**Common vendor IDs:**
- Intel: `0x8086`
- AMD: `0x1002`
- NVIDIA: `0x10de`

### Other Sections

- `backlight` - Display backlight configuration
- `platform_profile` - Power/performance profiles
- `dmi` - System/BIOS information
- `keyboard_backlight` - Keyboard LED configuration
- `proc` - `/proc/cpuinfo` content
- `dev` - Device files (e.g., `/dev/tuxedo_io`)

See `profile-example.json` for a complete reference.

## Reactive Behaviors

The tool simulates kernel behavior for certain file writes:

### CPU Online/Offline

**Write:** `/sys/devices/system/cpu/cpuX/online` → `0` or `1`

**Effects:**
- Updates `/sys/devices/system/cpu/online` and `offline` lists
- Removes/restores `/sys/devices/system/cpu/cpuX/cpufreq/` directory

### CPU Frequency Scaling

**Write:** `/sys/devices/system/cpu/cpuX/cpufreq/scaling_governor`

**Effects:**
- `performance` → Sets `scaling_cur_freq` to `scaling_max_freq`
- `powersave` → Sets `scaling_cur_freq` to `scaling_min_freq`
- `userspace` → Uses `scaling_setspeed` value
- Other → Sets to middle of range

**Write:** `/sys/devices/system/cpu/cpuX/cpufreq/scaling_max_freq` or `scaling_min_freq`

**Effects:**
- Updates `scaling_cur_freq` to stay within new limits

### Display Backlight

**Write:** `/sys/class/backlight/*/brightness`

**Effects:**
- Updates corresponding `actual_brightness` to match

### Simple Updates

These files are updated directly without side effects:
- `/sys/devices/system/cpu/cpufreq/boost`
- `/sys/devices/system/cpu/intel_pstate/no_turbo`
- `/sys/devices/system/cpu/cpuX/cpufreq/energy_performance_preference`
- `/sys/firmware/acpi/platform_profile`
- `/sys/class/power_supply/BAT*/charge_control_end_threshold`
- Keyboard backlight and fan control files

## Testing

Run unit tests:
```bash
pytest test_tcc_mock_fs.py -v
```

Or:
```bash
python3 test_tcc_mock_fs.py
```

Test coverage includes:
- CPU list formatting/parsing
- Profile loading and validation
- Filesystem structure creation
- Reactive behaviors (CPU online/offline, frequency scaling, backlight)

## Development

### Project Structure

```
tcc-fs-mock/
├── tcc_mock_fs.py          # Main tool
├── test_tcc_mock_fs.py     # Unit tests
├── profile-example.json    # Example profile
├── requirements.txt        # Python dependencies
├── README.md               # This file
└── .gitignore              # Git ignore patterns
```

### Adding New Reactive Behaviors

1. Add the behavior to `ReactiveEngine.handle_write()`
2. Implement the reaction method (e.g., `_handle_new_feature()`)
3. Add corresponding unit tests in `test_tcc_mock_fs.py`
4. Update this README

### Example: Adding a new reaction

```python
class ReactiveEngine:
    def handle_write(self, file_path: Path, new_value: str):
        # ... existing code ...

        # New feature
        elif '/new_feature/' in path_str:
            self._handle_new_feature(file_path, new_value)

    def _handle_new_feature(self, file_path: Path, new_value: str):
        """Handle new feature writes."""
        # Implement reaction logic
        self.logger.info(f"REACTION: New feature updated")
```

## Limitations

- Does not support FUSE filesystem overlay (uses real directories)
- Requires TCC to be built with PathConfig environment variable support
- File watching may have slight delays (depends on system)
- Not all sysfs file permissions are simulated (all files are writable)

## Contributing

This is a development/testing tool for TUXEDO Control Center. Contributions welcome!

## License

Same as TUXEDO Control Center (GPL-3.0)
