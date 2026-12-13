"""PyInstaller entry point for PlumbCenter (windowed exe).

`PlumbCenter.exe mcp` and `PlumbCenter.exe skill ...` run those CLI commands instead of the window.
MCP clients start the exe with pipes, so its stdio works although a windowed exe has no console.
"""
import sys

if __name__ == "__main__":
    if sys.argv[1:2] in (["mcp"], ["skill"]):
        if sys.stdout is None and sys.platform == "win32":   # started from a terminal: print there
            import ctypes
            if ctypes.windll.kernel32.AttachConsole(-1):
                sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8")
        from plumbcenter.cli import main as cli_main
        sys.exit(cli_main(sys.argv[1:]))
    from plumbcenter.gui.app import main
    sys.exit(main())
