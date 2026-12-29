import AppKit
import Foundation
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var serverProcess: Process?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let frame = NSRect(x: 0, y: 0, width: 1240, height: 820)
        window = NSWindow(
            contentRect: frame,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "NetPulse — מאבחן רשת Wi-Fi אוניברסלי"
        window.minSize = NSSize(width: 980, height: 660)
        window.backgroundColor = NSColor(calibratedRed: 0.027, green: 0.043, blue: 0.078, alpha: 1.0)
        window.titlebarAppearsTransparent = false
        window.appearance = NSAppearance(named: .darkAqua)
        window.center()

        let cfg = WKWebViewConfiguration()
        cfg.preferences.setValue(true, forKey: "developerExtrasEnabled")
        webView = WKWebView(frame: frame, configuration: cfg)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.setValue(false, forKey: "drawsBackground")

        let loadingHTML = """
        <html lang="he" dir="rtl"><body style="background:#070b14;color:#f1f5f9;font-family:-apple-system,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;flex-direction:column;gap:14px">
        <div style="font-size:28px;font-weight:800">⚡ NetPulse</div>
        <div style="color:#94a3b8;font-size:14px">מאתחל מנוע אבחון רשת חוצה-פלטפורמות...</div>
        </body></html>
        """
        webView.loadHTMLString(loadingHTML, baseURL: nil)

        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        startBackendServer()
    }

    private func startBackendServer() {
        guard let resURL = Bundle.main.resourceURL else { return }
        let appDir = resURL.appendingPathComponent("app")

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = ["-u", "-m", "netpulse_core.server", "0"]
        proc.currentDirectoryURL = appDir

        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        env["PATH"] = "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        proc.environment = env

        let outPipe = Pipe()
        let errPipe = Pipe()
        proc.standardOutput = outPipe
        proc.standardError = errPipe

        var loaded = false
        var buffer = ""
        outPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let chunk = String(data: data, encoding: .utf8) else { return }
            buffer += chunk
            if !loaded, let range = buffer.range(of: "NETPULSE_READY ") {
                let tail = buffer[range.upperBound...]
                if let nl = tail.firstIndex(of: "\n") {
                    let urlStr = String(tail[..<nl]).trimmingCharacters(in: .whitespacesAndNewlines)
                    loaded = true
                    DispatchQueue.main.async {
                        if let url = URL(string: urlStr) {
                            self?.webView.load(URLRequest(url: url))
                        }
                    }
                }
            }
        }

        do {
            try proc.run()
            self.serverProcess = proc
        } catch {
            let errHTML = "<html dir='rtl'><body style='background:#070b14;color:#fca5a5;font-family:-apple-system;padding:40px'><h2>שגיאה בהפעלת מנוע Python</h2><p>\(error.localizedDescription)</p></body></html>"
            webView.loadHTMLString(errHTML, baseURL: nil)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let url = navigationAction.request.url, url.scheme == "blob" {
            decisionHandler(.cancel)
            saveReportViaNativePanel()
            return
        }
        decisionHandler(.allow)
    }

    private func saveReportViaNativePanel() {
        webView.evaluateJavaScript("document.getElementById('reportPre') ? document.getElementById('reportPre').textContent : ''") { result, _ in
            guard let text = result as? String, !text.isEmpty else { return }
            let panel = NSSavePanel()
            panel.title = "שמירת דוח אבחון רשת"
            panel.nameFieldStringValue = "netpulse-wifi-report.txt"
            if panel.runModal() == .OK, let url = panel.url {
                try? text.write(to: url, atomically: true, encoding: .utf8)
            }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let p = serverProcess, p.isRunning {
            p.terminate()
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
