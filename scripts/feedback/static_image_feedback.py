#!/usr/bin/env python3
"""
static_image_feedback.py
Collects feedback on static background images for improving classification.
Two-tier feedback: Quick data quality issues + slower preference ratings.
"""

import json
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Literal
import threading
import time

try:
    from config_loader import STATIC_DIR
    CONFIG_AVAILABLE = True
except ImportError:
    CONFIG_AVAILABLE = False
    STATIC_DIR = Path("static_backgrounds")

class FeedbackPrompt:
    """Non-intrusive feedback prompt that appears in upper-right corner"""
    
    def __init__(self, image_path: Path, expected_time: str, current_location: str):
        self.image_path = image_path
        self.expected_time = expected_time  # e.g., "morning", "afternoon", "night"
        self.current_location = current_location
        self.feedback = None
        self.root = None
        
    def show_quick_validation(self, timeout: int = 5) -> Optional[Dict]:
        """
        Quick data quality check - times out fast.
        Appears FIRST to catch obvious classification errors.
        """
        self.root = tk.Tk()
        self.root.title("Image Classification Check")
        
        # Position in upper-right, don't steal focus
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        window_width = 350
        window_height = 180
        
        x_position = screen_width - window_width - 20
        y_position = 20
        
        self.root.geometry(f"{window_width}x{window_height}+{x_position}+{y_position}")
        self.root.attributes('-topmost', True)
        self.root.attributes('-toolwindow', True)  # Remove from taskbar
        
        # Don't steal focus on Windows
        self.root.attributes('-alpha', 0.95)
        self.root.overrideredirect(False)
        
        # Content
        frame = ttk.Frame(self.root, padding="10")
        frame.grid(row=0, column=0, sticky="nsew")
        
        # Warning styling
        title = ttk.Label(frame, text="⚠️ Image Classification Check", 
                         font=('Segoe UI', 10, 'bold'))
        title.grid(row=0, column=0, columnspan=2, pady=(0, 10))
        
        # Image info
        info_text = f"Image: {self.image_path.name}\n"
        info_text += f"Location: {self.current_location}\n"
        info_text += f"Expected time: {self.expected_time}"
        
        info_label = ttk.Label(frame, text=info_text, font=('Segoe UI', 9))
        info_label.grid(row=1, column=0, columnspan=2, pady=(0, 10), sticky="w")
        
        question = ttk.Label(frame, text="Does this match the current time of day?",
                            font=('Segoe UI', 9, 'bold'))
        question.grid(row=2, column=0, columnspan=2, pady=(0, 10))
        
        # Quick action buttons
        def report_mismatch():
            self.feedback = {
                'type': 'classification_error',
                'image_path': str(self.image_path),
                'expected_time': self.expected_time,
                'current_location': self.current_location,
                'timestamp': datetime.now().isoformat(),
                'user_action': 'mismatch',
                'priority': 'high'  # For pipeline improvement
            }
            self.root.quit()
        
        def looks_good():
            self.feedback = {
                'type': 'validation',
                'image_path': str(self.image_path),
                'expected_time': self.expected_time,
                'timestamp': datetime.now().isoformat(),
                'user_action': 'confirmed',
                'priority': 'low'
            }
            self.root.quit()
        
        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=3, column=0, columnspan=2, pady=(10, 0))
        
        mismatch_btn = ttk.Button(btn_frame, text="❌ Wrong Time", 
                                  command=report_mismatch, width=15)
        mismatch_btn.pack(side='left', padx=5)
        
        ok_btn = ttk.Button(btn_frame, text="✓ Looks Good", 
                           command=looks_good, width=15)
        ok_btn.pack(side='left', padx=5)
        
        # Countdown timer
        countdown_label = ttk.Label(frame, text=f"Auto-closes in {timeout}s...",
                                   font=('Segoe UI', 8), foreground='gray')
        countdown_label.grid(row=4, column=0, columnspan=2, pady=(10, 0))
        
        # Auto-close timer
        def countdown(remaining):
            if remaining > 0 and self.feedback is None:
                countdown_label.config(text=f"Auto-closes in {remaining}s...")
                self.root.after(1000, countdown, remaining - 1)
            elif self.feedback is None:
                # Timeout - no feedback given
                self.feedback = {
                    'type': 'timeout',
                    'image_path': str(self.image_path),
                    'timestamp': datetime.now().isoformat(),
                    'user_action': 'no_response'
                }
                self.root.quit()
        
        countdown(timeout)
        
        # Keyboard shortcuts
        self.root.bind('<Escape>', lambda e: looks_good())
        self.root.bind('y', lambda e: looks_good())
        self.root.bind('n', lambda e: report_mismatch())
        
        self.root.mainloop()
        
        try:
            self.root.destroy()
        except:
            pass
        
        return self.feedback
    
    def show_preference_rating(self, timeout: int = 15) -> Optional[Dict]:
        """
        Slower preference rating - for favorites/aesthetic choices.
        Only shows if user wants to rate (optional).
        """
        self.root = tk.Tk()
        self.root.title("Rate This Image")
        
        # Position in upper-right
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        window_width = 300
        window_height = 200
        
        x_position = screen_width - window_width - 20
        y_position = 20
        
        self.root.geometry(f"{window_width}x{window_height}+{x_position}+{y_position}")
        self.root.attributes('-topmost', True)
        self.root.attributes('-toolwindow', True)
        self.root.attributes('-alpha', 0.95)
        
        # Content
        frame = ttk.Frame(self.root, padding="10")
        frame.grid(row=0, column=0, sticky="nsew")
        
        title = ttk.Label(frame, text="💝 Personal Preference", 
                         font=('Segoe UI', 10, 'bold'))
        title.grid(row=0, column=0, columnspan=5, pady=(0, 10))
        
        info = ttk.Label(frame, text=self.image_path.name, 
                        font=('Segoe UI', 8))
        info.grid(row=1, column=0, columnspan=5, pady=(0, 10))
        
        question = ttk.Label(frame, text="How much do you like this image?")
        question.grid(row=2, column=0, columnspan=5, pady=(0, 10))
        
        # Star rating
        rating_var = tk.IntVar(value=0)
        star_frame = ttk.Frame(frame)
        star_frame.grid(row=3, column=0, columnspan=5, pady=(0, 10))
        
        def rate(stars):
            self.feedback = {
                'type': 'preference',
                'image_path': str(self.image_path),
                'rating': stars,
                'timestamp': datetime.now().isoformat(),
                'priority': 'medium'
            }
            self.root.quit()
        
        for i in range(1, 6):
            btn = ttk.Button(star_frame, text=f"{'⭐' * i}", 
                           command=lambda s=i: rate(s), width=12)
            btn.pack(side='left', padx=2)
        
        # Skip button
        skip_btn = ttk.Button(frame, text="Skip", 
                             command=lambda: rate(0), width=15)
        skip_btn.grid(row=4, column=0, columnspan=5, pady=(10, 0))
        
        # Countdown
        countdown_label = ttk.Label(frame, text=f"Auto-skips in {timeout}s...",
                                   font=('Segoe UI', 8), foreground='gray')
        countdown_label.grid(row=5, column=0, columnspan=5, pady=(10, 0))
        
        def countdown(remaining):
            if remaining > 0 and self.feedback is None:
                countdown_label.config(text=f"Auto-skips in {remaining}s...")
                self.root.after(1000, countdown, remaining - 1)
            elif self.feedback is None:
                self.feedback = {
                    'type': 'preference_timeout',
                    'image_path': str(self.image_path),
                    'timestamp': datetime.now().isoformat(),
                    'rating': 0
                }
                self.root.quit()
        
        countdown(timeout)
        
        # Keyboard shortcuts (1-5 for stars)
        for i in range(1, 6):
            self.root.bind(str(i), lambda e, s=i: rate(s))
        self.root.bind('<Escape>', lambda e: rate(0))
        
        self.root.mainloop()
        
        try:
            self.root.destroy()
        except:
            pass
        
        return self.feedback


class FeedbackManager:
    """Manages feedback data and exports for pipeline improvement"""
    
    def __init__(self, feedback_file: Path = Path("image_feedback.json")):
        self.feedback_file = feedback_file
        self.feedback_data = self.load_feedback()
    
    def load_feedback(self) -> Dict:
        """Load existing feedback data"""
        if self.feedback_file.exists():
            try:
                with open(self.feedback_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            'classification_errors': [],
            'preferences': [],
            'validations': [],
            'statistics': {
                'total_prompts': 0,
                'total_responses': 0,
                'classification_errors_count': 0,
                'favorites_count': 0
            }
        }
    
    def save_feedback(self, feedback: Dict):
        """Save feedback and update statistics"""
        if not feedback:
            return
        
        feedback_type = feedback.get('type')
        
        if feedback_type == 'classification_error':
            self.feedback_data['classification_errors'].append(feedback)
            self.feedback_data['statistics']['classification_errors_count'] += 1
        elif feedback_type == 'preference':
            self.feedback_data['preferences'].append(feedback)
            if feedback.get('rating', 0) >= 4:
                self.feedback_data['statistics']['favorites_count'] += 1
        elif feedback_type == 'validation':
            self.feedback_data['validations'].append(feedback)
        
        self.feedback_data['statistics']['total_prompts'] += 1
        if feedback.get('user_action') != 'no_response':
            self.feedback_data['statistics']['total_responses'] += 1
        
        # Save to file
        with open(self.feedback_file, 'w', encoding='utf-8') as f:
            json.dump(self.feedback_data, f, ensure_ascii=False, indent=2)
        
        print(f"[Feedback] Saved {feedback_type}: {feedback.get('user_action', 'unknown')}")
    
    def get_classification_errors(self) -> list:
        """Get all reported classification errors for pipeline improvement"""
        return self.feedback_data.get('classification_errors', [])
    
    def get_favorites(self, min_rating: int = 4) -> list:
        """Get favorite images"""
        return [f for f in self.feedback_data.get('preferences', []) 
                if f.get('rating', 0) >= min_rating]
    
    def export_for_training(self, output_file: Path):
        """Export feedback in format suitable for ML training"""
        training_data = {
            'errors': self.get_classification_errors(),
            'favorites': self.get_favorites(),
            'metadata': self.feedback_data.get('statistics', {})
        }
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(training_data, f, ensure_ascii=False, indent=2)
        
        print(f"[Export] Training data saved to {output_file}")


def prompt_for_feedback(image_path: Path, expected_time: str, 
                       current_location: str, enable_preference: bool = True):
    """
    Show two-tier feedback prompts.
    1. Quick validation (5s timeout) - catches classification errors
    2. Optional preference rating (15s timeout) - for favorites
    """
    manager = FeedbackManager()
    prompt = FeedbackPrompt(image_path, expected_time, current_location)
    
    # Tier 1: Quick validation (always shown)
    validation_feedback = prompt.show_quick_validation(timeout=5)
    if validation_feedback:
        manager.save_feedback(validation_feedback)
        
        # If user reported an error, don't bother with preference rating
        if validation_feedback.get('user_action') == 'mismatch':
            return
    
    # Tier 2: Preference rating (optional, longer timeout)
    if enable_preference:
        time.sleep(0.5)  # Brief pause between prompts
        preference_feedback = prompt.show_preference_rating(timeout=15)
        if preference_feedback and preference_feedback.get('rating', 0) > 0:
            manager.save_feedback(preference_feedback)


# Example usage
if __name__ == "__main__":
    # Test the feedback system
    test_image = Path("static_backgrounds/manual_labels/test_image.jpg")
    
    prompt_for_feedback(
        image_path=test_image,
        expected_time="morning",
        current_location="Tokyo",
        enable_preference=True
    )
    
    # View statistics
    manager = FeedbackManager()
    print("\nFeedback Statistics:")
    print(json.dumps(manager.feedback_data['statistics'], indent=2))
    
    print("\nClassification Errors:")
    for error in manager.get_classification_errors()[-5:]:  # Last 5
        print(f"  - {error['image_path']}: {error['user_action']}")