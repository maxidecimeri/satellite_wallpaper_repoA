# monitor_roles.py
"""
Monitor role management utilities.
Handles monitor role configuration and provides utilities for role-based monitor filtering.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Literal
from dataclasses import dataclass

# Type definitions
MonitorRole = Literal["live_satellite", "static", "disabled"]

@dataclass
class MonitorRoleConfig:
    """Configuration for monitor roles."""
    roles: Dict[int, MonitorRole]
    default_role: MonitorRole = "static"
    
    def get_role(self, monitor_index: int) -> MonitorRole:
        """Get the role for a specific monitor index."""
        return self.roles.get(monitor_index, self.default_role)
    
    def get_monitors_by_role(self, role: MonitorRole) -> List[int]:
        """Get all monitor indices that have the specified role."""
        return [idx for idx, r in self.roles.items() if r == role]
    
    def is_static_monitor(self, monitor_index: int) -> bool:
        """Check if a monitor should display static wallpapers."""
        return self.get_role(monitor_index) == "static"
    
    def is_live_monitor(self, monitor_index: int) -> bool:
        """Check if a monitor should display live satellite imagery."""
        return self.get_role(monitor_index) == "live_satellite"
    
    def is_disabled_monitor(self, monitor_index: int) -> bool:
        """Check if a monitor is disabled."""
        return self.get_role(monitor_index) == "disabled"

def load_monitor_roles(config_path: Optional[Path] = None) -> MonitorRoleConfig:
    """
    Load monitor role configuration from runtime_config.json.
    
    Args:
        config_path: Optional path to config file. Defaults to config/runtime_config.json
        
    Returns:
        MonitorRoleConfig object with role mappings
    """
    if config_path is None:
        config_path = Path("config/runtime_config.json")
    
    if not config_path.exists():
        print(f"[WARN] Config file not found: {config_path}. Using default roles.")
        return MonitorRoleConfig(roles={})
    
    try:
        config_data = json.loads(config_path.read_text(encoding="utf-8"))
        monitor_roles_raw = config_data.get("monitor_roles", {})
        
        # Convert string keys to integers
        roles = {}
        for key, value in monitor_roles_raw.items():
            try:
                monitor_idx = int(key)
                if value in ["live_satellite", "static", "disabled"]:
                    roles[monitor_idx] = value
                else:
                    print(f"[WARN] Invalid role '{value}' for monitor {monitor_idx}. Using default.")
            except ValueError:
                print(f"[WARN] Invalid monitor index '{key}'. Skipping.")
        
        return MonitorRoleConfig(roles=roles)
        
    except Exception as e:
        print(f"[ERROR] Failed to load monitor roles config: {e}")
        return MonitorRoleConfig(roles={})

def get_live_monitor_index(config: Optional[MonitorRoleConfig] = None) -> Optional[int]:
    """
    Get the index of the live satellite monitor.
    
    Args:
        config: Optional MonitorRoleConfig. If None, loads from config file.
        
    Returns:
        Monitor index for live satellite display, or None if not found
    """
    if config is None:
        config = load_monitor_roles()
    
    live_monitors = config.get_monitors_by_role("live_satellite")
    if live_monitors:
        return live_monitors[0]  # Return the first live monitor
    
    return None

def get_static_monitor_indices(config: Optional[MonitorRoleConfig] = None) -> List[int]:
    """
    Get all monitor indices that should display static wallpapers.
    
    Args:
        config: Optional MonitorRoleConfig. If None, loads from config file.
        
    Returns:
        List of monitor indices for static wallpapers
    """
    if config is None:
        config = load_monitor_roles()
    
    return config.get_monitors_by_role("static")

def assign_role_to_new_monitor(monitor_index: int, config_path: Optional[Path] = None) -> MonitorRole:
    """
    Assign a role to a newly detected monitor that isn't in the config.
    Defaults to 'static' as specified in the requirements.
    
    Args:
        monitor_index: Index of the new monitor
        config_path: Optional path to config file
        
    Returns:
        The assigned role (always 'static' for new monitors)
    """
    print(f"[INFO] New monitor {monitor_index} detected. Assigning default role: static")
    return "static"

def update_monitor_roles(new_roles: Dict[int, MonitorRole], config_path: Optional[Path] = None) -> bool:
    """
    Update monitor roles in the configuration file.
    
    Args:
        new_roles: Dictionary of monitor_index -> role mappings to add/update
        config_path: Optional path to config file
        
    Returns:
        True if successful, False otherwise
    """
    if config_path is None:
        config_path = Path("config/runtime_config.json")
    
    try:
        # Load existing config
        if config_path.exists():
            config_data = json.loads(config_path.read_text(encoding="utf-8"))
        else:
            config_data = {}
        
        # Ensure monitor_roles section exists
        if "monitor_roles" not in config_data:
            config_data["monitor_roles"] = {}
        
        # Update roles (convert int keys to strings for JSON)
        for monitor_idx, role in new_roles.items():
            config_data["monitor_roles"][str(monitor_idx)] = role
        
        # Write back to file
        config_path.write_text(json.dumps(config_data, indent=2), encoding="utf-8")
        print(f"[INFO] Updated monitor roles in {config_path}")
        return True
        
    except Exception as e:
        print(f"[ERROR] Failed to update monitor roles: {e}")
        return False

if __name__ == "__main__":
    # Test the monitor role configuration
    print("Testing monitor role configuration...")
    
    config = load_monitor_roles()
    print(f"Loaded config: {config}")
    
    print(f"Live monitor: {get_live_monitor_index(config)}")
    print(f"Static monitors: {get_static_monitor_indices(config)}")
    
    # Test role checking for each monitor
    for i in range(5):  # Test first 5 monitors
        role = config.get_role(i)
        print(f"Monitor {i}: {role}")