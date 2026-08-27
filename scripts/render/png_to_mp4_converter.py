#!/usr/bin/env python3
"""
Enhanced Satellite Wallpaper PNG to MP4 Converter
Integrates with satellite fetcher output structure and manifest.json files.
Preserves view configuration metadata and handles timestamped directories.
Uses config_loader.py for secure path management.
"""

import os
import json
import subprocess
import argparse
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import shutil
from dataclasses import dataclass, asdict
from datetime import datetime

# Import your existing config system
try:
    from config_loader import OUTPUT_BASE_DIR, build_view_key, canonicalize
    CONFIG_AVAILABLE = True
except ImportError:
    print("Warning: config_loader.py not found. Using fallback configuration.")
    CONFIG_AVAILABLE = False
    OUTPUT_BASE_DIR = Path("processed-images")

def load_runtime_config(runtime_path: Path) -> Optional[Dict]:
    """Load runtime_config.json with per-view FPS and timing settings"""
    try:
        with open(runtime_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"Warning: Could not load runtime config from {runtime_path}: {e}")
        return None

def get_view_settings(view_key: str, runtime_config: Optional[Dict], 
                     default_fps: float, default_freeze: float) -> Tuple[float, float]:
    """Get FPS and freeze duration for a specific view from runtime config"""
    if not runtime_config:
        return default_fps, default_freeze
    
    # Check view-specific settings first
    view_settings = runtime_config.get('views', {}).get(view_key, {})
    if view_settings:
        fps = view_settings.get('fps', default_fps)
        # Convert hold_last_sec to freeze_duration
        freeze_duration = view_settings.get('hold_last_sec', default_freeze * fps) / fps
        return fps, freeze_duration
    
    # Fall back to defaults from runtime config
    defaults = runtime_config.get('defaults', {})
    fps = defaults.get('fps', default_fps)
    freeze_duration = defaults.get('hold_last_sec', default_freeze * fps) / fps
    
    return fps, freeze_duration

@dataclass
class ConversionConfig:
    """Configuration for PNG to MP4 conversion"""
    input_dir: Optional[Path] = None  # Will default to OUTPUT_BASE_DIR if None
    output_dir: Optional[Path] = None  # Will be created relative to input_dir if None
    fps: float = 2.0
    freeze_duration: float = 5.0
    resolution: str = "1920x1080"
    quality: str = "high"
    loop_count: int = 0
    preserve_metadata: bool = True
    
    def __post_init__(self):
        """Set intelligent defaults using config_loader paths"""
        if self.input_dir is None:
            self.input_dir = OUTPUT_BASE_DIR
        
        if self.output_dir is None:
            # Default output to wallpapers/ subdirectory next to processed-images
            self.output_dir = self.input_dir.parent / "wallpapers"

@dataclass
class ViewMetadata:
    """Metadata from satellite view configuration"""
    view_key: str
    satellite: str
    sector: str
    image_type: str
    num_images: str
    time_step: str
    timestamp: str
    source_zip: str
    frame_count: int

class EnhancedSatelliteConverter:
    """Enhanced converter that integrates with satellite fetcher output"""
    
    QUALITY_PRESETS = {
        'high': {'crf': 15, 'preset': 'medium'},
        'medium': {'crf': 20, 'preset': 'fast'},
        'low': {'crf': 25, 'preset': 'veryfast'}
    }
    
    def __init__(self, config: ConversionConfig):
        self.config = config
        self.temp_dir = Path("temp_conversion")
        self.metadata_log = []
        
    def validate_ffmpeg(self) -> bool:
        """Check if ffmpeg is available"""
        try:
            result = subprocess.run(['ffmpeg', '-version'], 
                                  capture_output=True, text=True)
            return result.returncode == 0
        except FileNotFoundError:
            print("Error: ffmpeg not found. Please install ffmpeg and add it to PATH.")
            return False
    
    def load_manifest(self, manifest_path: Path) -> Optional[Dict]:
        """Load manifest.json from satellite fetcher"""
        try:
            with open(manifest_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Warning: Could not load manifest from {manifest_path}: {e}")
            return None
    
    def extract_view_metadata(self, view_dir: Path, timestamp_dir: Path, 
                            manifest_data: Optional[Dict]) -> ViewMetadata:
        """Extract metadata from view directory and manifest"""
        if manifest_data:
            view_info = manifest_data.get('view', {})
            source_info = manifest_data.get('source', {})
            
            return ViewMetadata(
                view_key=manifest_data.get('view_key', view_dir.name),
                satellite=view_info.get('sat', 'Unknown'),
                sector=view_info.get('sec', 'Unknown'),
                image_type=view_info.get('im', 'Unknown'),
                num_images=view_info.get('num', '60'),
                time_step=view_info.get('step', '10 min'),
                timestamp=source_info.get('parsed_timestamp', timestamp_dir.name),
                source_zip=source_info.get('zip_filename', 'Unknown'),
                frame_count=len(manifest_data.get('frames', []))
            )
        else:
            # Fallback parsing from directory names using your canonicalization
            if CONFIG_AVAILABLE:
                # Try to reverse-engineer the view from the canonical directory name
                view_key = view_dir.name
            else:
                view_key = view_dir.name
                
            return ViewMetadata(
                view_key=view_key,
                satellite='Unknown',
                sector='Unknown', 
                image_type='Unknown',
                num_images='Unknown',
                time_step='Unknown',
                timestamp=timestamp_dir.name,
                source_zip='Unknown',
                frame_count=0
            )
    
    def get_satellite_sequences(self) -> Dict[str, Tuple[List[Path], Path, ViewMetadata]]:
        """Find all satellite PNG sequences with metadata"""
        sequences = {}
        
        for view_dir in self.config.input_dir.iterdir():
            if not view_dir.is_dir():
                continue
                
            print(f"Scanning view directory: {view_dir.name}")
            
            # Look for timestamped subdirectories
            timestamp_dirs = []
            for timestamp_dir in view_dir.iterdir():
                if timestamp_dir.is_dir() and re.match(r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}', timestamp_dir.name):
                    timestamp_dirs.append(timestamp_dir)
            
            if timestamp_dirs:
                # Use the most recent timestamp directory
                latest_dir = max(timestamp_dirs, key=lambda d: d.name)
                png_files = sorted(list(latest_dir.glob("*.png")))
                
                if png_files:
                    # Load manifest if available
                    manifest_path = latest_dir / "manifest.json"
                    manifest_data = self.load_manifest(manifest_path) if manifest_path.exists() else None
                    
                    # Extract metadata
                    metadata = self.extract_view_metadata(view_dir, latest_dir, manifest_data)
                    metadata.frame_count = len(png_files)  # Update with actual count
                    
                    sequences[view_dir.name] = (png_files, latest_dir, metadata)
                    print(f"  ✓ Found {len(png_files)} PNG files from {metadata.timestamp}")
                    print(f"    Satellite: {metadata.satellite}")
                    print(f"    Sector: {metadata.sector} | Type: {metadata.image_type}")
                else:
                    print(f"  ⚠ No PNG files found in {latest_dir}")
            else:
                # Fallback: check for PNGs directly in view directory
                png_files = sorted(list(view_dir.glob("*.png")))
                if png_files:
                    manifest_data = self.load_manifest(view_dir / "manifest.json")
                    metadata = self.extract_view_metadata(view_dir, view_dir, manifest_data)
                    metadata.frame_count = len(png_files)
                    
                    sequences[view_dir.name] = (png_files, view_dir, metadata)
                    print(f"  ✓ Found {len(png_files)} PNG files (legacy structure)")
        
        return sequences
    
    def prepare_staging_directory(self, png_files: List[Path], view_key: str, 
                                metadata: ViewMetadata, view_fps: float, view_freeze: float) -> Path:
        """Prepare staging directory like your existing deploy script workflow"""
        staging_view_dir = self.config.staging_dir / view_key
        staging_view_dir.mkdir(parents=True, exist_ok=True)
        
        # Clear existing staging files
        for existing_file in staging_view_dir.glob("frame_*"):
            existing_file.unlink()
        
        # Copy/hardlink original sequence with frame_XX naming (like your deploy script)
        for i, png_file in enumerate(png_files, 1):  # Start at 1 like your WE workflow
            dest = staging_view_dir / f"frame_{i:02d}.png"
            if self.config.use_staging:
                # Use hardlink like your runtime_config suggests
                try:
                    dest.hardlink_to(png_file)
                except OSError:
                    # Fallback to copy if hardlink fails (different drives, etc.)
                    shutil.copy2(png_file, dest)
            else:
                shutil.copy2(png_file, dest)
        
        # Duplicate last frame for freeze effect (like your deploy script)
        last_frame_path = staging_view_dir / f"frame_{len(png_files):02d}.png"
        freeze_frames = int(view_freeze * view_fps)
        
        for i in range(freeze_frames):
            frame_num = len(png_files) + 1 + i  # Continue numbering
            dest = staging_view_dir / f"frame_{frame_num:02d}.png"
            if self.config.use_staging:
                try:
                    dest.hardlink_to(last_frame_path)
                except OSError:
                    shutil.copy2(last_frame_path, dest)
            else:
                shutil.copy2(last_frame_path, dest)
        
        total_frames = len(png_files) + freeze_frames
        print(f"  Staged {total_frames} frames in {staging_view_dir}")
        print(f"  Original: {len(png_files)} + Freeze: {freeze_frames}")
        
        return staging_view_dir
    
    def prepare_sequence_with_freeze(self, png_files: List[Path], 
                                   sequence_name: str, metadata: ViewMetadata,
                                   view_fps: float, view_freeze: float) -> Path:
        """Prepare PNG sequence - either staging workflow or temp workflow"""
        
        if self.config.use_staging:
            # Use staging workflow like your existing deploy script
            return self.prepare_staging_directory(png_files, metadata.view_key, 
                                                metadata, view_fps, view_freeze)
        else:
            # Use temporary directory workflow (original approach)
            seq_temp_dir = self.temp_dir / sequence_name
            seq_temp_dir.mkdir(parents=True, exist_ok=True)
            
            # Copy original sequence
            for i, png_file in enumerate(png_files):
                dest = seq_temp_dir / f"frame_{i:04d}.png"
                shutil.copy2(png_file, dest)
            
            # Add frozen frames using view-specific FPS and freeze duration
            last_frame = png_files[-1]
            freeze_frames = int(view_freeze * view_fps)
            
            for i in range(freeze_frames):
                frame_num = len(png_files) + i
                dest = seq_temp_dir / f"frame_{frame_num:04d}.png"
                shutil.copy2(last_frame, dest)
            
            total_frames = len(png_files) + freeze_frames
            loop_duration = len(png_files) / view_fps
            freeze_duration = freeze_frames / view_fps
            total_duration = loop_duration + freeze_duration
            
            print(f"  Prepared {total_frames} frames ({len(png_files)} + {freeze_frames} freeze)")
            print(f"  Duration: {loop_duration:.1f}s animation + {freeze_duration:.1f}s freeze = {total_duration:.1f}s total")
            print(f"  Using view settings: {view_fps} FPS, {view_freeze:.1f}s freeze")
            
            return seq_temp_dir
    
    def get_image_dimensions(self, image_path: Path) -> tuple:
        """Get image dimensions using ffprobe"""
        cmd = [
            'ffprobe', '-v', 'quiet', '-print_format', 'json',
            '-show_streams', str(image_path)
        ]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            data = json.loads(result.stdout)
            stream = data['streams'][0]
            return int(stream['width']), int(stream['height'])
        except Exception as e:
            print(f"  Warning: Could not get dimensions for {image_path}: {e}")
            return 1920, 1080
    
    def convert_sequence_to_mp4(self, sequence_dir: Path, output_path: Path,
                              metadata: ViewMetadata, view_fps: float, view_freeze: float) -> bool:
        """Convert PNG sequence to MP4 with view-specific settings"""
        
        quality = self.QUALITY_PRESETS[self.config.quality]
        
        # Get image dimensions
        first_image = next(sequence_dir.glob("frame_*.png"))
        img_width, img_height = self.get_image_dimensions(first_image)
        
        # Parse target resolution
        target_width, target_height = map(int, self.config.resolution.split('x'))
        
        # Calculate scaling and padding
        scale_x = target_width / img_width
        scale_y = target_height / img_height
        scale = min(scale_x, scale_y)
        
        scaled_width = int(img_width * scale)
        scaled_height = int(img_height * scale)
        
        pad_x = (target_width - scaled_width) // 2
        pad_y = (target_height - scaled_height) // 2
        
        # Build ffmpeg command using view-specific FPS
        cmd = [
            'ffmpeg', '-y',
            '-framerate', str(view_fps),
            '-i', str(sequence_dir / 'frame_%04d.png'),
            '-vf', (
                f'scale={scaled_width}:{scaled_height},'
                f'pad={target_width}:{target_height}:{pad_x}:{pad_y}:black'
            ),
            '-c:v', 'libx264',
            '-crf', str(quality['crf']),
            '-preset', quality['preset'],
            '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart',
        ]
        
        # Add metadata to MP4 if preserving
        if self.config.preserve_metadata:
            cmd.extend([
                '-metadata', f'title={metadata.view_key}',
                '-metadata', f'artist=Satellite Wallpaper System',
                '-metadata', f'comment=Satellite: {metadata.satellite} | Sector: {metadata.sector} | Type: {metadata.image_type} | Timestamp: {metadata.timestamp} | FPS: {view_fps}',
                '-metadata', f'genre=Satellite Imagery',
                '-metadata', f'date={metadata.timestamp[:10]}',  # YYYY-MM-DD
            ])
        
        if self.config.loop_count == 0:
            cmd.extend(['-stream_loop', '-1'])
        elif self.config.loop_count > 1:
            cmd.extend(['-stream_loop', str(self.config.loop_count - 1)])
        
        cmd.append(str(output_path))
        
        print(f"  Converting to MP4 (FPS: {view_fps}, Freeze: {view_freeze:.1f}s)...")
        print(f"  Original: {img_width}x{img_height} → Target: {target_width}x{target_height}")
        print(f"  Scaled: {scaled_width}x{scaled_height}, Padding: {pad_x}x{pad_y}")
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if result.returncode == 0:
                print(f"  ✓ Successfully converted {output_path.name}")
                return True
            else:
                print(f"  ✗ Error converting:")
                print(f"    {result.stderr}")
                return False
        except subprocess.TimeoutExpired:
            print(f"  ✗ Timeout converting {sequence_dir.name}")
            return False
        except Exception as e:
            print(f"  ✗ Exception: {e}")
            return False
    
    def create_conversion_log(self) -> Path:
        """Create a detailed log of all conversions"""
        log_data = {
            'conversion_timestamp': datetime.now().isoformat(),
            'config': asdict(self.config),
            'sequences': self.metadata_log
        }
        
        log_path = self.config.output_dir / "conversion_log.json"
        with open(log_path, 'w', encoding='utf-8') as f:
            json.dump(log_data, f, ensure_ascii=False, indent=2, default=str)
        
        return log_path
    
    def cleanup_temp(self):
        """Clean up temporary files (but preserve staging if using staging workflow)"""
        if self.temp_dir.exists() and not self.config.use_staging:
            shutil.rmtree(self.temp_dir)
        elif self.config.use_staging:
            print(f"Staging directory preserved: {self.config.staging_dir}")
            # Note: staging files left for potential WE project use or manual inspection
    
    def convert_all_sequences(self, runtime_config: Optional[Dict] = None) -> Dict[str, bool]:
        """Convert all satellite sequences to MP4"""
        if not self.validate_ffmpeg():
            return {}
        
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        
        sequences = self.get_satellite_sequences()
        if not sequences:
            print("No satellite PNG sequences found!")
            return {}
        
        results = {}
        
        try:
            for sequence_name, (png_files, source_dir, metadata) in sequences.items():
                print(f"\n{'='*60}")
                print(f"Processing: {sequence_name}")
                print(f"{'='*60}")
                
                # Get view-specific settings from runtime config
                view_fps, view_freeze = get_view_settings(
                    metadata.view_key, 
                    runtime_config, 
                    self.config.fps, 
                    self.config.freeze_duration
                )
                
                # Prepare sequence with view-specific timing
                seq_temp_dir = self.prepare_sequence_with_freeze(
                    png_files, sequence_name, metadata, view_fps, view_freeze
                )
                
                # Convert to MP4 with view-specific settings
                output_path = self.config.output_dir / f"{sequence_name}.mp4"
                success = self.convert_sequence_to_mp4(
                    seq_temp_dir, output_path, metadata, view_fps, view_freeze
                )
                results[sequence_name] = success
                
                # Log metadata with view-specific settings
                log_entry = {
                    'sequence_name': sequence_name,
                    'success': success,
                    'metadata': asdict(metadata),
                    'settings': {
                        'fps': view_fps,
                        'freeze_duration': view_freeze,
                        'resolution': self.config.resolution,
                        'quality': self.config.quality
                    },
                    'output_file': str(output_path) if success else None,
                    'file_size_mb': round(output_path.stat().st_size / (1024 * 1024), 1) if success and output_path.exists() else 0
                }
                self.metadata_log.append(log_entry)
                
                if success:
                    print(f"  Output: {output_path} ({log_entry['file_size_mb']} MB)")
        
        finally:
            self.cleanup_temp()
        
        # Create conversion log
        if self.config.preserve_metadata:
            log_path = self.create_conversion_log()
            print(f"\nConversion log saved: {log_path}")
        
        return results

def load_views_config(config_path: Path) -> Optional[List[Dict]]:
    """Load views configuration"""
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"Warning: Could not load views config from {config_path}: {e}")
        return None

def main():
    parser = argparse.ArgumentParser(
        description="Enhanced satellite PNG to MP4 converter"
    )
    parser.add_argument("input_dir", type=Path, nargs='?',
                       help="Directory containing satellite view directories (default: from config_loader)")
    parser.add_argument("output_dir", type=Path, nargs='?',
                       help="Output directory for MP4 files (default: wallpapers/ next to input)")
    parser.add_argument("--staging-dir", type=Path,
                       help="Staging directory (default: staging/ next to input)")
    parser.add_argument("--use-staging", action="store_true",
                       help="Use staging workflow like existing deploy script")
    parser.add_argument("--fps", type=float, 
                       help="Override FPS for all views (default: use runtime_config.json)")
    parser.add_argument("--freeze-duration", type=float,
                       help="Override freeze duration (default: use runtime_config.json)")
    parser.add_argument("--resolution", default="1920x1080",
                       help="Target resolution (default: 1920x1080)")
    parser.add_argument("--quality", choices=['high', 'medium', 'low'],
                       default='high', help="Video quality (default: high)")
    parser.add_argument("--views-config", type=Path, default="views_config.json",
                       help="Path to views_config.json file (default: views_config.json)")
    parser.add_argument("--runtime-config", type=Path, default="runtime_config.json",
                       help="Path to runtime_config.json file (default: runtime_config.json)")
    parser.add_argument("--no-metadata", action="store_true",
                       help="Skip metadata preservation")
    parser.add_argument("--ignore-runtime-config", action="store_true",
                       help="Ignore runtime_config.json and use command-line settings only")
    
    args = parser.parse_args()
    
    # Load runtime config for per-view settings
    runtime_config = None
    if not args.ignore_runtime_config and args.runtime_config and args.runtime_config.exists():
        runtime_config = load_runtime_config(args.runtime_config)
        if runtime_config:
            print(f"Loaded runtime config with per-view FPS and timing settings")
            
            # Show loaded settings
            defaults = runtime_config.get('defaults', {})
            views = runtime_config.get('views', {})
            print(f"  Default FPS: {defaults.get('fps', 'not set')}")
            print(f"  Default hold time: {defaults.get('hold_last_sec', 'not set')}s")
            if views:
                print(f"  View-specific settings for {len(views)} views:")
                for view_key, settings in views.items():
                    print(f"    {view_key}: {settings.get('fps', 'default')} FPS, {settings.get('hold_last_sec', 'default')}s hold")
    
    # Load views config if available
    views_config = None
    if args.views_config and args.views_config.exists():
        views_config = load_views_config(args.views_config)
        if views_config:
            print(f"Loaded views config with {len(views_config)} configurations")
    
    # Create configuration with runtime config defaults
    default_fps = 2.0
    default_freeze = 5.0
    
    if runtime_config and not args.ignore_runtime_config:
        defaults = runtime_config.get('defaults', {})
        if 'fps' in defaults:
            default_fps = defaults['fps']
        if 'hold_last_sec' in defaults:
            default_freeze = defaults['hold_last_sec'] / default_fps  # Convert to duration
    
    config = ConversionConfig(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        staging_dir=args.staging_dir,
        use_staging=args.use_staging,
        fps=args.fps if args.fps is not None else default_fps,
        freeze_duration=args.freeze_duration if args.freeze_duration is not None else default_freeze,
        resolution=args.resolution,
        quality=args.quality,
        preserve_metadata=not args.no_metadata
    )
    
    print(f"\nSatellite Wallpaper Conversion")
    print(f"{'='*50}")
    print(f"Input Directory: {config.input_dir}")
    print(f"Output Directory: {config.output_dir}")
    if config.use_staging:
        print(f"Staging Directory: {config.staging_dir}")
        print(f"Workflow: Deploy-script compatible staging")
    else:
        print(f"Workflow: Direct temporary processing")
    print(f"Base FPS: {config.fps} | Base Freeze: {config.freeze_duration}s")
    print(f"Resolution: {config.resolution} | Quality: {config.quality}")
    print(f"Metadata Preservation: {'Enabled' if config.preserve_metadata else 'Disabled'}")
    if CONFIG_AVAILABLE:
        print(f"Using config_loader.py paths: ✓")
    else:
        print(f"Config loader not found - using fallback paths: ⚠")
    
    if runtime_config and not args.ignore_runtime_config:
        print(f"Runtime config integration: ✓ (per-view settings will override base settings)")
    else:
        print(f"Runtime config integration: ✗ (using base settings for all views)")
    print()
    
    # Convert all sequences with runtime config
    converter = EnhancedSatelliteConverter(config)
    results = converter.convert_all_sequences(runtime_config if not args.ignore_runtime_config else None)
    
    # Summary
    print(f"\n{'='*60}")
    print(f"CONVERSION SUMMARY")
    print(f"{'='*60}")
    successful = sum(1 for success in results.values() if success)
    total = len(results)
    print(f"Successfully converted: {successful}/{total} sequences")
    
    if successful > 0:
        print(f"\nMP4 wallpapers created in: {config.output_dir}")
        if config.use_staging:
            print(f"Staged frames preserved in: {config.staging_dir}")
            print("(Compatible with your existing WE deploy workflow)")
        print("\nTo set as Windows wallpaper:")
        print("1. Right-click desktop → Personalize → Background")
        print("2. Select 'Video' and browse to your MP4 files")
        print("\nNote: Each view used its configured FPS and freeze duration from runtime_config.json")
    
    for name, success in results.items():
        status = "✓" if success else "✗"
        print(f"  {status} {name}")

if __name__ == "__main__":
    main()