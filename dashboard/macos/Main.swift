import AppKit
import WebKit

private let root = URL(string: "http://127.0.0.1:8501/")!
private let server = "com.garmin.dashboard.server"

@main
@MainActor final class Dashboard: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    private let app = NSApplication.shared
    private var window: NSWindow!
    private var view: WKWebView!
    private var loading: NSTextField!
    private var waiting = false

    static func main() {
        let delegate = Dashboard()
        delegate.app.delegate = delegate
        delegate.app.setActivationPolicy(.regular)
        withExtendedLifetime(delegate) { delegate.app.run() }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        func group(_ title: String, _ items: [(String, Selector, String)]) {
            let section = NSMenu(title: title)
            menu.addItem(withTitle: title, action: nil, keyEquivalent: "").submenu = section
            for (text, action, key) in items {
                let item = section.addItem(withTitle: text, action: action, keyEquivalent: key)
                if self.responds(to: action) { item.target = self }
            }
        }
        group("Garmin Dashboard", [
            ("Hide Garmin Dashboard", #selector(NSApplication.hide(_:)), "h"),
            ("Quit Garmin Dashboard", #selector(NSApplication.terminate(_:)), "q")])
        group("File", [("Open in Browser", #selector(openInBrowser), "b"),
                       ("Close Window", #selector(NSWindow.performClose(_:)), "w")])
        group("Edit", [("Undo", Selector(("undo:")), "z"), ("Cut", #selector(NSText.cut(_:)), "x"),
                        ("Copy", #selector(NSText.copy(_:)), "c"), ("Paste", #selector(NSText.paste(_:)), "v"),
                        ("Select All", #selector(NSText.selectAll(_:)), "a")])
        group("View", [("Reload Dashboard", #selector(reload), "r"),
                       ("Zoom In", #selector(zoomIn), "="), ("Zoom Out", #selector(zoomOut), "-"),
                       ("Actual Size", #selector(resetZoom), "0")])
        group("Window", [("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
                         ("Zoom", #selector(NSWindow.performZoom(_:)), "")])
        app.mainMenu = menu
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        view = WKWebView(frame: .zero, configuration: cfg)
        view.navigationDelegate = self
        view.uiDelegate = self
        view.allowsMagnification = true
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1440, height: 950)
        let rect = NSRect(x: 0, y: 0, width: min(1390, screen.width - 50), height: min(956, screen.height - 70))
        window = NSWindow(contentRect: rect, styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Garmin Dashboard"
        window.minSize = NSSize(width: 820, height: 600)
        window.isReleasedWhenClosed = false
        window.center()
        window.setFrameAutosaveName("GarminDashboard")
        window.contentView = view
        loading = NSTextField(labelWithString: "Opening your dashboard…")
        loading.textColor = .secondaryLabelColor
        loading.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(loading)
        NSLayoutConstraint.activate([loading.centerXAnchor.constraint(equalTo: view.centerXAnchor),
                                     loading.centerYAnchor.constraint(equalTo: view.centerYAnchor)])
        window.makeKeyAndOrderFront(nil)
        app.activate(ignoringOtherApps: true)
        reload()
    }

    @objc func openInBrowser() { NSWorkspace.shared.open(root) }
    @objc func zoomIn() { view.pageZoom = min(1.65, view.pageZoom + 0.1) }
    @objc func zoomOut() { view.pageZoom = max(0.7, view.pageZoom - 0.1) }
    @objc func resetZoom() { view.pageZoom = 1 }
    @objc func reload() {
        guard !waiting else { return }
        waiting = true
        let job = Process()
        job.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        job.arguments = ["kickstart", "gui/\(getuid())/\(server)"]
        try? job.run()
        Task { await connect() }
    }

    private func connect() async {
        var request = URLRequest(url: root.appendingPathComponent("app/static/dashboard.txt"),
                                 cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 2)
        request.httpShouldHandleCookies = false
        for _ in 0..<28 {
            if let (data, response) = try? await URLSession.shared.data(for: request),
               response.url?.host == root.host,
               String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines) == server {
                waiting = false
                loading.isHidden = true
                view.load(URLRequest(url: root))
                return
            }
            try? await Task.sleep(nanoseconds: 450_000_000)
        }
        waiting = false
        let alert = NSAlert()
        alert.messageText = "The local dashboard is unavailable"
        alert.informativeText = "Keep the Garmin project in its installed location. If it moved, run scripts/install-dashboard-app.sh from the project."
        alert.addButton(withTitle: "Retry")
        alert.addButton(withTitle: "Quit")
        if alert.runModal() == .alertFirstButtonReturn { reload() } else { app.terminate(nil) }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { reload() }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if url.scheme == root.scheme && url.host == root.host && url.port == root.port {
            decisionHandler(.allow)
            return
        }
        if action.navigationType == .linkActivated && url.scheme == "https" &&
            ["platform.openai.com", "developers.openai.com"].contains(url.host ?? "") {
            NSWorkspace.shared.open(url)
        }
        decisionHandler(.cancel)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}
