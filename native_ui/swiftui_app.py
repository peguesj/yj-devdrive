"""Native macOS window app via PyObjC + AppKit.

Full native NSWindow with toolbar, sidebar, and detail view for DTF + BTAU.
Install: pip install pyobjc-framework-Cocoa
Run: python3 -m native_ui.swiftui_app
"""

from __future__ import annotations

import threading
from pathlib import Path

try:
    import AppKit
    import objc
    from Foundation import NSObject, NSMakeRect, NSLog
except ImportError:
    raise SystemExit("PyObjC not installed. Run: pip install pyobjc-framework-Cocoa")

from dtf.types import format_size


# ---------------------------------------------------------------------------
# Application Delegate
# ---------------------------------------------------------------------------

class AppDelegate(NSObject):
    """Main application delegate."""

    window = objc.ivar()
    split_view = objc.ivar()
    sidebar_table = objc.ivar()
    detail_text = objc.ivar()
    scan_data = objc.ivar()

    def applicationDidFinishLaunching_(self, notification: objc.objc_object) -> None:
        self.scan_data = []
        self._build_window()
        self._build_toolbar()
        self._run_scan()

    def _build_window(self) -> None:
        frame = NSMakeRect(200, 200, 900, 600)
        style = (
            AppKit.NSTitledWindowMask
            | AppKit.NSClosableWindowMask
            | AppKit.NSResizableWindowMask
            | AppKit.NSMiniaturizableWindowMask
        )
        self.window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, style, AppKit.NSBackingStoreBuffered, False
        )
        self.window.setTitle_("YJ DevDrive - DTF + BTAU")
        self.window.setMinSize_(AppKit.NSMakeSize(600, 400))

        # Split view
        self.split_view = AppKit.NSSplitView.alloc().initWithFrame_(
            self.window.contentView().bounds()
        )
        self.split_view.setVertical_(True)
        self.split_view.setDividerStyle_(AppKit.NSSplitViewDividerStyleThin)
        self.split_view.setAutoresizingMask_(
            AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable
        )

        # Sidebar (table view in scroll view)
        sidebar_scroll = AppKit.NSScrollView.alloc().initWithFrame_(
            NSMakeRect(0, 0, 250, 600)
        )
        self.sidebar_table = AppKit.NSTableView.alloc().initWithFrame_(
            sidebar_scroll.bounds()
        )
        col = AppKit.NSTableColumn.alloc().initWithIdentifier_("category")
        col.setWidth_(240)
        col.headerCell().setStringValue_("Categories")
        self.sidebar_table.addTableColumn_(col)
        self.sidebar_table.setDelegate_(self)
        self.sidebar_table.setDataSource_(self)
        sidebar_scroll.setDocumentView_(self.sidebar_table)
        sidebar_scroll.setHasVerticalScroller_(True)

        # Detail view (text view in scroll view)
        detail_scroll = AppKit.NSScrollView.alloc().initWithFrame_(
            NSMakeRect(0, 0, 650, 600)
        )
        self.detail_text = AppKit.NSTextView.alloc().initWithFrame_(
            detail_scroll.bounds()
        )
        self.detail_text.setEditable_(False)
        self.detail_text.setFont_(
            AppKit.NSFont.monospacedSystemFontOfSize_weight_(12, AppKit.NSFontWeightRegular)
        )
        detail_scroll.setDocumentView_(self.detail_text)
        detail_scroll.setHasVerticalScroller_(True)

        self.split_view.addSubview_(sidebar_scroll)
        self.split_view.addSubview_(detail_scroll)
        self.split_view.setPosition_ofDividerAtIndex_(250, 0)

        self.window.contentView().addSubview_(self.split_view)
        self.window.makeKeyAndOrderFront_(None)

    def _build_toolbar(self) -> None:
        toolbar = AppKit.NSToolbar.alloc().initWithIdentifier_("MainToolbar")
        toolbar.setDisplayMode_(AppKit.NSToolbarDisplayModeIconAndLabel)
        toolbar.setDelegate_(self)
        self.window.setToolbar_(toolbar)

    # -- Toolbar delegate --

    def toolbarAllowedItemIdentifiers_(self, toolbar: objc.objc_object) -> list:
        return ["scan", "clean", "backup", AppKit.NSToolbarFlexibleSpaceItemIdentifier]

    def toolbarDefaultItemIdentifiers_(self, toolbar: objc.objc_object) -> list:
        return ["scan", "clean", AppKit.NSToolbarFlexibleSpaceItemIdentifier, "backup"]

    def toolbar_itemForItemIdentifier_willBeInsertedIntoToolbar_(
        self, toolbar: objc.objc_object, identifier: str, flag: bool
    ) -> objc.objc_object:
        item = AppKit.NSToolbarItem.alloc().initWithItemIdentifier_(identifier)
        if identifier == "scan":
            item.setLabel_("Scan")
            item.setToolTip_("Scan cache directories")
            item.setTarget_(self)
            item.setAction_(objc.selector(self.onScan_, signature=b"v@:@"))
        elif identifier == "clean":
            item.setLabel_("Clean Safe")
            item.setToolTip_("Clean safe caches")
            item.setTarget_(self)
            item.setAction_(objc.selector(self.onClean_, signature=b"v@:@"))
        elif identifier == "backup":
            item.setLabel_("Backup")
            item.setToolTip_("Backup devdrive")
            item.setTarget_(self)
            item.setAction_(objc.selector(self.onBackup_, signature=b"v@:@"))
        return item

    # -- Table view data source --

    def numberOfRowsInTableView_(self, table: objc.objc_object) -> int:
        return len(self.scan_data) if self.scan_data else 0

    def tableView_objectValueForTableColumn_row_(
        self, table: objc.objc_object, column: objc.objc_object, row: int
    ) -> str:
        if self.scan_data and 0 <= row < len(self.scan_data):
            cat = self.scan_data[row]
            return f"{cat.category.name} ({format_size(cat.total_size_bytes)})"
        return ""

    # -- Table view delegate --

    def tableViewSelectionDidChange_(self, notification: objc.objc_object) -> None:
        row = self.sidebar_table.selectedRow()
        if self.scan_data and 0 <= row < len(self.scan_data):
            cat = self.scan_data[row]
            lines = [
                f"Category: {cat.category.name}",
                f"Description: {cat.category.description}",
                f"Severity: {cat.category.severity.value}",
                f"Total Size: {format_size(cat.total_size_bytes)}",
                f"Files: {cat.total_file_count}",
                "",
                "Paths:",
            ]
            for mp in sorted(cat.measured_paths, key=lambda m: m.size_bytes, reverse=True):
                if mp.size_bytes > 0:
                    lines.append(f"  {mp.path}  ({format_size(mp.size_bytes)})")
            self.detail_text.setString_("\n".join(lines))

    # -- Actions --

    def _run_scan(self) -> None:
        def _scan() -> None:
            try:
                from dtf.pipeline import run_scan
                result = run_scan()
                self.scan_data = sorted(
                    result.categories,
                    key=lambda c: c.total_size_bytes,
                    reverse=True,
                )
                self.sidebar_table.reloadData()
                self.detail_text.setString_(
                    f"Scan complete: {format_size(result.total_size_bytes)} reclaimable "
                    f"across {result.total_file_count} files"
                )
            except Exception as e:
                NSLog(f"Scan error: {e}")
                self.detail_text.setString_(f"Scan error: {e}")

        threading.Thread(target=_scan, daemon=True).start()

    @objc.python_method
    def onScan_(self, sender: objc.objc_object) -> None:
        self.detail_text.setString_("Scanning...")
        self._run_scan()

    @objc.python_method
    def onClean_(self, sender: objc.objc_object) -> None:
        def _clean() -> None:
            try:
                from dtf.pipeline import run_cleanup
                report = run_cleanup(max_severity_str="safe", dry_run=False)
                self.detail_text.setString_(f"Freed {format_size(report.total_bytes_freed)}")
                self._run_scan()
            except Exception as e:
                self.detail_text.setString_(f"Clean error: {e}")

        self.detail_text.setString_("Cleaning safe caches...")
        threading.Thread(target=_clean, daemon=True).start()

    @objc.python_method
    def onBackup_(self, sender: objc.objc_object) -> None:
        self.detail_text.setString_("Backup via CLI: btau backup <volume>")


def main() -> None:
    app = AppKit.NSApplication.sharedApplication()
    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
    app.activateIgnoringOtherApps_(True)
    AppKit.NSApp.run()


if __name__ == "__main__":
    main()
