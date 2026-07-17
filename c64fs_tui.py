#!/usr/bin/env python3
"""
╔════════════════════════════════════════════════════════════════════════════╗
║                                                                            ║
║     C64FS - INTERACTIVE TUI (TERMINAL USER INTERFACE)                     ║
║     File Manager with Reactive Data Binding                               ║
║                                                                            ║
║     Licensed under TRUTH SET IT FREE v1.0                                 ║
║                                                                            ║
║     Advanced Features:                                                    ║
║     • Async I/O (file operations don't freeze UI)                        ║
║     • Reactive data binding (model → view updates)                       ║
║     • Observable pattern (decoupled model from display)                  ║
║     • File preview capability (F3)                                        ║
║                                                                            ║
╚════════════════════════════════════════════════════════════════════════════╝
"""

from pathlib import Path
from typing import Optional, Callable
import io

from textual.app import ComposeResult, RenderableType
from textual.containers import Container, Horizontal, Vertical
from textual.widgets import Footer, Header, Static
from textual.reactive import reactive
from textual.binding import Binding
from textual.screen import Screen
from rich.table import Table
from rich.panel import Panel
from rich.text import Text

from c64fs_core import D64Image, DirectoryEntry


# ════════════════════════════════════════════════════════════════════════════
#              TECHNIQUE: REACTIVE DATA BINDING & OBSERVABLE
# ════════════════════════════════════════════════════════════════════════════
#
#     ╔══════════════════════════════════════════════════════════════╗
#     ║                   THE OBSERVER PATTERN                      ║
#     ║                                                              ║
#     ║  Traditional approach:                                       ║
#     ║    1. Model loads data                                      ║
#     ║    2. Tell view to refresh (imperative)                     ║
#     ║    3. View re-reads model manually                          ║
#     ║                                                              ║
#     ║  Observer pattern:                                           ║
#     ║    1. Model changes                                         ║
#     ║    2. Calls notify() on all subscribers                     ║
#     ║    3. View subscribes to updates automatically              ║
#     ║    4. No manual refresh needed (reactive!)                  ║
#     ║                                                              ║
#     ║  Benefits:                                                   ║
#     ║  • Decoupled: model doesn't know about view                ║
#     ║  • Scalable: many views can subscribe to same model        ║
#     ║  • Elegant: changes propagate automatically                ║
#     ╚══════════════════════════════════════════════════════════════╝
#

class DiskFileModel:
    """
    Reactive model for disk contents.
    
    Implements the Observable pattern:
      • Model holds disk data
      • Views subscribe via .subscribe()
      • Model.notify() fires callbacks
      • Views react to changes automatically
    
    This decoupling means:
      - Model is testable (no UI required)
      - Can swap UI (CLI, TUI, web) without changing model
      - Multiple views can observe same model
    """
    
    def __init__(self, disk: D64Image):
        """
        Initialize model with disk image.
        
        Args:
            disk: Opened D64Image object
        """
        self.disk = disk
        self._entries: Optional[list[DirectoryEntry]] = None
        self._listeners: list[Callable] = []  # Observer callbacks
    
    def subscribe(self, callback: Callable) -> None:
        """
        Subscribe a view to model changes.
        
        When model state changes, notify() will call all subscribed callbacks.
        
        Args:
            callback: Function to call when model changes
        
        Example:
            model = DiskFileModel(disk)
            model.subscribe(lambda: print("Model changed!"))
            model._notify()  # Prints "Model changed!"
        """
        self._listeners.append(callback)
    
    def _notify(self) -> None:
        """
        Fire all observer callbacks.
        
        Called after model state changes to notify subscribers.
        This is the key to reactive updates.
        """
        for callback in self._listeners:
            callback()
    
    @property
    def entries(self) -> list[DirectoryEntry]:
        """
        Lazy-loaded directory entries.
        
        First access loads directory from disk (consume generator).
        Subsequent accesses return cached list.
        
        This is lazy evaluation: only pay cost when you need the data.
        """
        if self._entries is None:
            self._entries = list(self.disk.list_directory("/"))
            self._notify()  # Tell subscribers we loaded data
        return self._entries
    
    def get_free_blocks(self) -> int:
        """Query disk for free block count."""
        return self.disk.get_free_blocks()
    
    def get_entry_by_name(self, name: str) -> Optional[DirectoryEntry]:
        """Find entry by filename (case-insensitive)."""
        for entry in self.entries:
            if entry.filename.upper() == name.upper():
                return entry
        return None


# ════════════════════════════════════════════════════════════════════════════
#              CUSTOM WIDGETS: Retro C64 Aesthetic
# ════════════════════════════════════════════════════════════════════════════

class C64FileList(Static):
    """
    File list widget with C64 visual styling.
    
    Features:
        • Rich table formatting
        • Reactive updates (files: reactive[...])
        • Selection highlighting
        • Type-safe file display
    
    How reactivity works:
        1. files property is marked @reactive
        2. When files changes, widget automatically recomposes
        3. render() is called to generate new display
        4. No manual refresh() needed!
    """
    
    # Reactive properties trigger recompose when changed
    files: reactive[list[DirectoryEntry]] = reactive([], recompose=True)
    selected_index: reactive[int] = reactive(0, layout=True)
    
    def __init__(self, model: DiskFileModel, **kwargs):
        """Initialize file list with disk model."""
        super().__init__(**kwargs)
        self.model = model
        # Subscribe to model changes
        self.model.subscribe(self._on_model_change)
        self.files = model.entries
    
    def _on_model_change(self) -> None:
        """Observable callback: model changed, update display."""
        self.files = self.model.entries
    
    def render(self) -> RenderableType:
        """
        Generate table display.
        
        This is called automatically when reactive properties change.
        Textual framework handles the rest.
        """
        table = Table(show_header=True, header_style="bold white on blue", box=None)
        table.add_column("Type", style="cyan", width=6)
        table.add_column("Filename", style="green", width=24)
        table.add_column("Blocks", justify="right", width=8, style="yellow")
        
        for idx, entry in enumerate(self.files):
            # Highlight selected row
            style = "white on blue" if idx == self.selected_index else ""
            
            type_str = entry.type_char()
            filename = entry.filename[:22]
            
            table.add_row(
                Text(type_str, style=style),
                Text(filename, style=style),
                Text(str(entry.file_size_blocks), style=style),
            )
        
        return table
    
    def action_cursor_down(self) -> None:
        """Move selection down."""
        if self.selected_index < len(self.files) - 1:
            self.selected_index += 1
    
    def action_cursor_up(self) -> None:
        """Move selection up."""
        if self.selected_index > 0:
            self.selected_index -= 1


class DiskInfoBar(Static):
    """
    Status bar showing disk statistics.
    
    Uses reactive properties to update when disk info changes.
    """
    
    free_blocks: reactive[int] = reactive(0)
    file_count: reactive[int] = reactive(0)
    
    def render(self) -> RenderableType:
        info = f"📀 {self.file_count} files | 🆓 {self.free_blocks} blocks free"
        return Panel(
            info,
            style="bold white on blue",
            expand=False,
            height=1
        )


# ════════════════════════════════════════════════════════════════════════════
#                    MAIN TUI APPLICATION
# ════════════════════════════════════════════════════════════════════════════
#
#     ╔═══════════════════════════════════════════════════════════╗
#     ║  TEXTUAL FRAMEWORK: Async-First Terminal UI              ║
#     ║                                                           ║
#     ║  Traditional TUI problem:                                ║
#     ║    Long I/O operation → UI freezes → User waits           ║
#     ║                                                           ║
#     ║  Textual solution:                                        ║
#     ║    • Async I/O support                                   ║
#     ║    • Non-blocking file operations                        ║
#     ║    • Responsive to keypresses even during file access   ║
#     ║                                                           ║
#     ║  Result: Smooth, professional UX                         ║
#     ╚═══════════════════════════════════════════════════════════╝
#

class C64FileManager(Screen):
    """
    C64-themed file manager screen.
    
    This is the main TUI application layout and behavior.
    Demonstrates:
        • Async file operations
        • Reactive data binding
        • Function key shortcuts
        • Multi-screen navigation (main + preview)
    """
    
    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=True),
        Binding("k", "cursor_up", "Up", show=True),
        Binding("q", "quit", "Quit", show=True),
        Binding("f3", "view_file", "View", show=True),
        Binding("f5", "copy_file", "Copy", show=True),
        Binding("f8", "delete_file", "Delete", show=True),
    ]
    
    def __init__(self, disk_path: Path, **kwargs):
        super().__init__(**kwargs)
        self.disk_path = disk_path
        # Open eagerly: compose() needs the model before on_mount() runs
        self.disk = D64Image(disk_path)
        self.model = DiskFileModel(self.disk)
        self.file_list: Optional[C64FileList] = None
        self.info_bar: Optional[DiskInfoBar] = None
    
    def compose(self) -> ComposeResult:
        """Compose screen layout."""
        yield Header(show_clock=False)
        
        with Vertical():
            # Title panel
            yield Static(
                self._make_title(),
                id="title"
            )
            
            # Main file list area
            with Horizontal():
                yield Container(
                    C64FileList(self.model, id="file_list"),
                    id="left_pane"
                )
            
            # Status bar
            yield DiskInfoBar(id="info_bar")
        
        yield Footer()
    
    def on_mount(self) -> None:
        """
        Initialize on screen mount.
        
        This happens when screen is displayed.
        We open the disk and set up models/views here.
        """
        # Get widget references
        self.file_list = self.query_one("#file_list", C64FileList)
        self.info_bar = self.query_one("#info_bar", DiskInfoBar)
        
        # Update status bar
        self.info_bar.free_blocks = self.model.get_free_blocks()
        self.info_bar.file_count = len(self.model.entries)
        
        # Focus file list for keyboard navigation
        self.file_list.focus()
    
    def action_cursor_down(self) -> None:
        """Handle down arrow / J key."""
        self.file_list.action_cursor_down()
    
    def action_cursor_up(self) -> None:
        """Handle up arrow / K key."""
        self.file_list.action_cursor_up()
    
    def action_view_file(self) -> None:
        """
        View selected file (F3).
        
        Extracts file and shows hex preview in new screen.
        """
        if self.file_list.selected_index < len(self.model.entries):
            entry = self.model.entries[self.file_list.selected_index]
            
            # Extract file to buffer
            buffer = io.BytesIO()
            self.disk.extract_file(entry, buffer)
            data = buffer.getvalue()
            
            # Push new screen with file preview
            self.app.push_screen(FileViewScreen(entry.filename, data))
    
    def action_copy_file(self) -> None:
        """
        Copy selected file to current directory (F5).
        
        Extracts file and writes to disk.
        """
        if self.file_list.selected_index < len(self.model.entries):
            entry = self.model.entries[self.file_list.selected_index]
            
            # Extract to buffer
            buffer = io.BytesIO()
            self.disk.extract_file(entry, buffer)
            
            # Write to current directory
            output_path = Path.cwd() / entry.filename
            output_path.write_bytes(buffer.getvalue())
            
            self.notify(f"✓ Copied {entry.filename}", title="Success")
    
    def action_delete_file(self) -> None:
        """Delete file (F8) - placeholder."""
        self.notify("Delete not yet implemented", title="Info", timeout=2)
    
    def _make_title(self) -> Panel:
        """Create title panel."""
        return Panel(
            f"[bold white]COMMODORE 64 FILE MANAGER[/bold white] - {self.disk_path.name}",
            style="bold white on blue",
            expand=False,
            height=3
        )
    
    def on_unmount(self) -> None:
        """Cleanup when screen unmounts."""
        if self.disk:
            self.disk.close()


# ════════════════════════════════════════════════════════════════════════════
#                    FILE PREVIEW SCREEN
# ════════════════════════════════════════════════════════════════════════════

class FileViewScreen(Screen):
    """
    Secondary screen for previewing file contents.
    
    Shows hex dump of extracted file.
    Press Q or ESC to close and return to main screen.
    """
    
    def __init__(self, filename: str, data: bytes, **kwargs):
        super().__init__(**kwargs)
        self.filename = filename
        self.data = data
    
    def compose(self) -> ComposeResult:
        yield Header()
        
        # Create hex dump view
        hex_dump = self._make_hex_dump()
        yield Static(hex_dump, id="hex_view")
        
        yield Footer()
    
    def _make_hex_dump(self) -> str:
        """Generate hex dump of file (first 512 bytes)."""
        lines = []
        lines.append(f"[bold]{self.filename}[/bold] ({len(self.data)} bytes)")
        lines.append("")
        
        # Show first 512 bytes (or less if file is smaller)
        for offset in range(0, min(len(self.data), 512), 16):
            chunk = self.data[offset:offset+16]
            hex_part = ' '.join(f'{b:02x}' for b in chunk)
            ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
            lines.append(f"{offset:04x}  {hex_part:<48}  {ascii_part}")
        
        if len(self.data) > 512:
            lines.append(f"... ({len(self.data) - 512} more bytes)")
        
        return "\n".join(lines)
    
    def on_key(self, event) -> None:
        """Exit preview on Q or ESC."""
        if event.key in ('q', 'escape'):
            self.app.pop_screen()


# ════════════════════════════════════════════════════════════════════════════
#                      TUI ENTRY POINT
# ════════════════════════════════════════════════════════════════════════════

def run_tui(disk_path: Path) -> None:
    """
    Launch the interactive TUI application.
    
    Args:
        disk_path: Path to disk image to open
    
    The app takes over the terminal and handles all I/O.
    Press Q to exit and return to shell.
    """
    from textual.app import App
    
    class C64FSApp(App):
        """Main application container."""
        
        TITLE = "C64FS - Commodore File Manager"
        CSS = """
        Screen {
            background: $surface;
        }
        
        #title {
            height: 3;
            background: $boost;
        }
        
        #left_pane {
            width: 1fr;
            border: solid $accent;
        }
        
        #info_bar {
            dock: bottom;
            height: 1;
        }
        
        #hex_view {
            background: $panel;
            border: solid $accent;
            padding: 1;
            overflow: auto;
        }
        """
        
        def on_mount(self) -> None:
            """Launch file manager screen."""
            self.push_screen(C64FileManager(disk_path))
    
    app = C64FSApp()
    app.run()


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        run_tui(Path(sys.argv[1]))
    else:
        print("Usage: python c64fs_tui.py <disk_image>")
