#!/usr/bin/env python3
"""
╔════════════════════════════════════════════════════════════════════════════╗
║                                                                            ║
║     C64FS - COMMAND-LINE INTERFACE                                        ║
║     Commodore 64 Disk Image Manager with Professional CLI Architecture   ║
║                                                                            ║
║     Licensed under TRUTH SET IT FREE v1.0                                 ║
║                                                                            ║
║     This module demonstrates:                                             ║
║     • Professional CLI design (Click framework)                           ║
║     • Rich terminal formatting                                            ║
║     • Context manager resource cleanup                                    ║
║     • Unix tool composability (stdin/stdout pipes)                        ║
║                                                                            ║
╚════════════════════════════════════════════════════════════════════════════╝
"""

import click
import sys
import io
from pathlib import Path
from typing import Optional
from rich.console import Console
from rich.table import Table
from rich.syntax import Syntax
from rich.panel import Panel
from rich.progress import Progress, BarColumn, DownloadColumn, TextColumn
from contextlib import contextmanager

from c64fs_core import D64Image, DiskImageFactory, DirectoryEntry


# ════════════════════════════════════════════════════════════════════════════
#                      CONSOLE OUTPUT MANAGEMENT
# ════════════════════════════════════════════════════════════════════════════
#
# Why separate consoles for stdout vs stderr?
#   - Normal output (tables, results) → stdout (can be piped)
#   - Error messages (failures, warnings) → stderr (can't be piped)
#   - Allows proper Unix tool composition:
#       ./c64fs list disk.d64 > files.txt
#       (table goes to files.txt, errors still visible in terminal)
#

console = Console()
err_console = Console(stderr=True, style="red")


# ════════════════════════════════════════════════════════════════════════════
#             TECHNIQUE: CONTEXT MANAGERS FOR RESOURCE LIFECYCLE
# ════════════════════════════════════════════════════════════════════════════
#
#          ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
#          ┃  RAII PATTERN: Resource Acquisition    ┃
#          ┃  Is Initialization                      ┃
#          ┃                                         ┃
#          ┃  Guarantees:                            ┃
#          ┃  1. Resource allocated on enter        ┃
#          ┃  2. Used in try block                   ┃
#          ┃  3. Cleaned up in finally              ┃
#          ┃  (even if exception thrown)            ┃
#          ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛
#
# Why it matters:
#   Open file handles leak memory. mmap objects consume resources.
#   Context managers GUARANTEE cleanup, even on errors.
#
# Usage:
#   with disk_image_context(path) as disk:
#       ... do stuff with disk ...
#   # Automatically closed, even if you raise an exception
#

@contextmanager
def disk_image_context(image_path: Path):
    """
    Context manager for safe disk image lifecycle.
    
    Ensures resources are cleaned up properly even on exceptions.
    This is RAII (Resource Acquisition Is Initialization) pattern.
    
    Example:
        with disk_image_context(Path('demo.d64')) as disk:
            for entry in disk.list_directory():
                print(entry.filename)
        # Guaranteed: disk.close() is called here, mmap is released
    
    Error handling:
        - FileNotFoundError: Image doesn't exist
        - ValueError: Unknown format
        - Both caught, formatted nicely, exit with proper code
    """
    disk = None
    try:
        disk = DiskImageFactory.open(image_path)
        yield disk
    except FileNotFoundError:
        err_console.print(f"[bold red]Error:[/bold red] Image not found: {image_path}")
        sys.exit(1)
    except ValueError as e:
        err_console.print(f"[bold red]Error:[/bold red] {e}")
        sys.exit(1)
    finally:
        if disk:
            disk.close()  # Always cleanup


# ════════════════════════════════════════════════════════════════════════════
#              CLI GROUP: COMPOSABLE COMMAND ARCHITECTURE
# ════════════════════════════════════════════════════════════════════════════
#
#     Professional CLI tools have this structure:
#       git              ← group
#       ├── git clone    ← subcommand
#       ├── git add      ← subcommand
#       ├── git commit   ← subcommand
#
#     Click handles:
#       ✓ Automatic help generation (--help)
#       ✓ Argument validation (type checking)
#       ✓ Command grouping and routing
#       ✓ Error handling
#
# Benefits for users:
#       ./c64fs --help              (shows available commands)
#       ./c64fs list --help         (shows options for list command)
#

@click.group(invoke_without_command=True)
@click.pass_context
def cli(ctx):
    """
    C64FS - Commodore 64 Disk Archive Manager
    
    Like 'zip', but for C64 disk images.
    Supports D64, D71, D81, DNP, DHD formats.
    
    Examples:
    
    \b
    c64fs list demo.d64
    c64fs extract demo.d64 ELITE.PRG -o ~/
    c64fs interactive demo.d64
    c64fs info demo.d64
    
    Licensed under TRUTH SET IT FREE - free to use, modify, share.
    """
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


# ════════════════════════════════════════════════════════════════════════════
#                          LIST COMMAND
# ════════════════════════════════════════════════════════════════════════════
#
#                    Display Files Like 'unzip -l'
#                         ┌─────────────────┐
#                         │📀 demo.d64      │
#                         ├─────────────────┤
#                         │PRG │ ELITE.PRG  │
#                         └─────────────────┘
#

@cli.command('list')
@click.argument('image', type=click.Path(exists=True))
@click.option('-l', '--long', is_flag=True, help='Long format with details')
@click.option('-h', '--human-readable', is_flag=True, help='Human-readable sizes')
def list_cmd(image: str, long: bool, human_readable: bool):
    """
    List files in disk image.
    
    Shows table of files with type and block count.
    Like: unzip -l archive.zip
    
    Options:
        -l, --long              Show extended details (T/S coordinates)
        -h, --human-readable    Format sizes nicely (10K, 5.2M, etc)
    """
    
    image_path = Path(image)
    
    with disk_image_context(image_path) as disk:
        # Get free space info
        free_blocks = disk.get_free_blocks()
        
        # Create rich table for output
        table = Table(title=f"📀 {image_path.name}")
        table.add_column("Type", style="cyan", width=6)
        table.add_column("Filename", style="green", width=20)
        table.add_column("Blocks", justify="right", width=8)
        if long:
            table.add_column("Track/Sector", style="yellow", width=12)
        
        count = 0
        total_size = 0
        
        # Iterate lazy directory (entries yielded on-demand)
        for entry in disk.list_directory("/"):
            count += 1
            size = entry.file_size_blocks
            total_size += size
            
            type_str = entry.type_char()
            # Clean up filename (strip nulls that PETSCII decoder may leave)
            filename = entry.filename.replace('\x00', '').replace('␀', '')
            
            if len(filename) > 20:
                filename = filename[:17] + "…"
            
            row = [type_str, filename, str(size)]
            if long:
                row.append(f"{entry.track},{entry.sector:02d}")
            
            table.add_row(*row)
        
        console.print(table)
        console.print(f"\n[bold]{count}[/bold] files, [bold]{total_size}[/bold] blocks used, [bold]{free_blocks}[/bold] blocks free")


# ════════════════════════════════════════════════════════════════════════════
#                       EXTRACT COMMAND
# ════════════════════════════════════════════════════════════════════════════
#
#          ╔════════════════════════════════════════════════╗
#          ║  STREAMING FILE EXTRACTION                    ║
#          ║                                                ║
#          ║  User asks: ./c64fs extract disk.d64 FILE    ║
#          ║                                                ║
#          ║  We:                                           ║
#          ║  1. Follow T/S chain (no size limit)          ║
#          ║  2. Stream to output (no buffer limit)        ║
#          ║  3. Support piping (FILE -p | hexdump)       ║
#          ║                                                ║
#          ║  Like: unzip -p archive.zip file.txt         ║
#          ║        ^ extract to stdout                    ║
#          ╚════════════════════════════════════════════════╝
#

@cli.command()
@click.argument('image', type=click.Path(exists=True))
@click.argument('files', nargs=-1, required=True)
@click.option('-o', '--output', type=click.Path(), default=".", help='Output directory')
@click.option('-p', '--pipe', is_flag=True, help='Output to stdout (for piping)')
def extract(image: str, files: tuple, output: str, pipe: bool):
    """
    Extract files from disk image.
    
    Works like unzip:
        c64fs extract disk.d64 ELITE.PRG           # Extract to current dir
        c64fs extract disk.d64 ELITE.PRG -o ~/     # Extract to directory
        c64fs extract disk.d64 ELITE.PRG -p        # Pipe to stdout
    
    Supports piping:
        c64fs extract disk.d64 FILE.BIN -p | hexdump -C
        c64fs extract disk.d64 PROG -p > program.bin
    
    Args:
        image: Path to D64/D71/D81/etc disk image
        files: One or more files to extract
    
    Options:
        -o, --output DIR    Where to save extracted files
        -p, --pipe          Output to stdout instead of files
    """
    
    image_path = Path(image)
    output_path = Path(output)
    
    # Validate output directory
    if not pipe:
        output_path.mkdir(parents=True, exist_ok=True)
        if not output_path.is_dir():
            err_console.print(f"Error: {output_path} is not a directory")
            sys.exit(1)
    
    with disk_image_context(image_path) as disk:
        # Build filename → entry lookup
        # (so we can find files by name, case-insensitive)
        entries_by_name = {}
        for entry in disk.list_directory("/"):
            entries_by_name[entry.filename.upper()] = entry
        
        # Extract requested files
        for filename in files:
            search_name = filename.upper()
            
            if search_name not in entries_by_name:
                err_console.print(f"[yellow]Warning:[/yellow] {filename} not found")
                continue
            
            entry = entries_by_name[search_name]
            
            # Extract to buffer (follow T/S chain)
            buffer = io.BytesIO()
            disk.extract_file(entry, buffer)
            file_data = buffer.getvalue()
            
            if pipe:
                # Stream to stdout (binary-safe)
                sys.stdout.buffer.write(file_data)
            else:
                # Write to file
                output_file = output_path / entry.filename
                output_file.write_bytes(file_data)
                console.print(f"✓ Extracted [bold]{entry.filename}[/bold] ({len(file_data)} bytes)")


# ════════════════════════════════════════════════════════════════════════════
#                        INFO COMMAND
# ════════════════════════════════════════════════════════════════════════════
#
#            Display Disk Metadata in Nice Panel Format
#

@cli.command()
@click.argument('image', type=click.Path(exists=True))
def info(image: str):
    """
    Show disk image metadata.
    
    Displays:
        - Format (D64, D71, D81, etc)
        - File size in bytes
        - Number of files
        - Free block count
        - Disk geometry (tracks and sectors)
    """
    
    image_path = Path(image)
    stat = image_path.stat()
    
    with disk_image_context(image_path) as disk:
        free_blocks = disk.get_free_blocks()
        
        # Count files (consume entire lazy generator)
        file_count = sum(1 for _ in disk.list_directory("/"))
        
        # Format output as nice panel
        panel = Panel(
            f"""[bold]Image:[/bold] {image_path.name}
[bold]Format:[/bold] {image_path.suffix.upper()}
[bold]Size:[/bold] {stat.st_size:,} bytes
[bold]Files:[/bold] {file_count}
[bold]Free Blocks:[/bold] {free_blocks}
[bold]Geometry:[/bold] 35 tracks × variable sectors""",
            title="📊 Disk Image Info",
            expand=False
        )
        console.print(panel)


# ════════════════════════════════════════════════════════════════════════════
#                      HEXDUMP COMMAND (FORENSICS)
# ════════════════════════════════════════════════════════════════════════════
#
#     ╔════════════════════════════════════════╗
#     ║  RAW BLOCK INSPECTION FOR DEBUGGING    ║
#     ║                                        ║
#     ║  Useful for:                           ║
#     ║  • Understanding disk structure       ║
#     ║  • Checking BAM (Block Alloc Map)    ║
#     ║  • Verifying directory entries       ║
#     ║  • Recovering corrupted disks        ║
#     ║                                        ║
#     ║  ./c64fs hexdump disk.d64 18 0       ║
#     ║           (track 18, sector 0 = BAM) ║
#     ╚════════════════════════════════════════╝
#

@cli.command()
@click.argument('image', type=click.Path(exists=True))
@click.argument('track', type=int)
@click.argument('sector', type=int)
@click.option('--raw', is_flag=True, help='Output raw hex without formatting')
def hexdump(image: str, track: int, sector: int, raw: bool):
    """
    Dump raw block data (for forensics/debugging).
    
    Shows hex and ASCII representation of any disk block.
    
    Useful blocks:
        Track 18, Sector 0   (BAM - Block Allocation Map)
        Track 18, Sector 1   (Directory listing)
        Track 10-17          (User data area)
    
    Example:
        c64fs hexdump demo.d64 18 0      # Show BAM
        c64fs hexdump demo.d64 18 1      # Show directory
        c64fs hexdump demo.d64 10 0      # Show first file block
    """
    
    image_path = Path(image)
    
    with disk_image_context(image_path) as disk:
        try:
            block = disk.read_block(track, sector)
            
            if raw:
                # Raw binary output (for piping to other tools)
                sys.stdout.buffer.write(block)
            else:
                # Formatted hex dump with ASCII
                console.print(f"[bold]Track {track}, Sector {sector}[/bold]")
                
                for offset in range(0, len(block), 16):
                    # Format hex bytes
                    hex_part = ' '.join(f'{b:02x}' for b in block[offset:offset+16])
                    # Format ASCII (printable chars only)
                    ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' 
                                       for b in block[offset:offset+16])
                    console.print(f"{offset:04x}  {hex_part:<48}  {ascii_part}")
        
        except Exception as e:
            err_console.print(f"Error reading block: {e}")
            sys.exit(1)


# ════════════════════════════════════════════════════════════════════════════
#                    INTERACTIVE COMMAND (TUI MODE)
# ════════════════════════════════════════════════════════════════════════════

@cli.command()
@click.argument('image', type=click.Path(exists=True))
def interactive(image: str):
    """
    Open disk image in interactive mode.
    
    Launches a TUI-based file manager with:
        • J/K keys: navigate up/down
        • F3: view file
        • F5: copy file  
        • F8: delete file (placeholder)
        • Q: quit
    
    Like Norton Commander for C64 disks!
    """
    
    try:
        from c64fs_tui import run_tui
        run_tui(Path(image))
    except ImportError:
        err_console.print("Error: TUI module not available")
        sys.exit(1)


# ════════════════════════════════════════════════════════════════════════════
#                      STATS COMMAND
# ════════════════════════════════════════════════════════════════════════════
#
#          Analyze disk usage by file type (visualization)
#

@cli.command()
@click.argument('image', type=click.Path(exists=True))
def stats(image: str):
    """
    Analyze disk image statistics.
    
    Shows breakdown of:
        - Number of files by type (PRG, SEQ, USR, etc)
        - Percentage distribution
        - Total blocks used
    """
    
    image_path = Path(image)
    
    with disk_image_context(image_path) as disk:
        # Collect statistics
        type_counts = {}
        total_blocks = 0
        files = list(disk.list_directory("/"))
        
        for entry in files:
            type_char = entry.type_char()
            type_counts[type_char] = type_counts.get(type_char, 0) + 1
            total_blocks += entry.file_size_blocks
        
        # Render statistics table
        table = Table(title="📈 File Type Distribution")
        table.add_column("Type", style="cyan")
        table.add_column("Count", justify="right")
        table.add_column("Percentage", justify="right")
        
        for ftype in sorted(type_counts.keys()):
            count = type_counts[ftype]
            pct = (count / len(files) * 100) if files else 0
            table.add_row(ftype, str(count), f"{pct:.1f}%")
        
        console.print(table)


# ════════════════════════════════════════════════════════════════════════════
#                            ENTRY POINT
# ════════════════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    cli()
