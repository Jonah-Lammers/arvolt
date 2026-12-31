import SafariServices
import SwiftUI
import WebKit

/// Full-screen web view with the Arvolt web app, plus the few things only a
/// native app can do: location, share sheet, haptics, connection check.
final class MainViewController: UIViewController {
    private var webView: WKWebView!
    private let cover = UIImageView(image: UIImage(named: "LaunchLogo"))
    private let location = LocationProvider()
    private var offline: UIHostingController<OfflineView>?
    private var lightStatusBar = true

    override var preferredStatusBarStyle: UIStatusBarStyle {
        offline == nil && lightStatusBar ? .lightContent : .darkContent
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(AppSchemeHandler(), forURLScheme: AppSchemeHandler.scheme)
        config.userContentController.addScriptMessageHandler(MessageProxy(self), contentWorld: .page, name: "arvolt")
        config.userContentController.addUserScript(Self.appLayer())

        webView = WKWebView(frame: view.bounds, configuration: config)
        webView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        webView.scrollView.contentInsetAdjustmentBehavior = .never     // the page uses env(safe-area-inset-*)
        webView.scrollView.bounces = false
        webView.allowsLinkPreview = false
        webView.navigationDelegate = self
        webView.uiDelegate = self
        #if DEBUG
        webView.isInspectable = true
        #endif
        view.addSubview(webView)

        cover.frame = view.bounds                                      // hides the page until it is set up
        cover.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        cover.contentMode = .center
        cover.backgroundColor = UIColor(named: "LaunchBackground")
        view.addSubview(cover)

        Task { await start() }
    }

    /// app/web/app.css + app.js, run after the page's own scripts.
    private static func appLayer() -> WKUserScript {
        func text(_ name: String) -> String {
            let url = Bundle.main.resourceURL!.appendingPathComponent("web/\(name)")
            return (try? String(contentsOf: url, encoding: .utf8)) ?? ""
        }
        let css = String(data: try! JSONEncoder().encode(text("app.css")), encoding: .utf8)!
        let source = "window.ARVOLT_APP_CSS = \(css);\n" + text("app.js")
        return WKUserScript(source: source, injectionTime: .atDocumentEnd, forMainFrameOnly: true)
    }

    private func start() async {
        if await Server.isReachable() {
            hideOffline()
            webView.load(URLRequest(url: AppSchemeHandler.startURL))
        } else {
            showOffline()
        }
    }

    private func showOffline() {
        guard offline == nil else { return }
        let host = UIHostingController(rootView: OfflineView { [weak self] in await self?.start() })
        addChild(host)
        host.view.frame = view.bounds
        host.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(host.view)
        host.didMove(toParent: self)
        offline = host
        setNeedsStatusBarAppearanceUpdate()
    }

    private func hideOffline() {
        offline?.willMove(toParent: nil)
        offline?.view.removeFromSuperview()
        offline?.removeFromParent()
        offline = nil
        setNeedsStatusBarAppearanceUpdate()
    }

    // MARK: Messages from app/web/app.js

    @MainActor
    fileprivate func handle(_ body: [String: Any]) async -> Any? {
        switch body["type"] as? String {
        case "ready":
            UIView.animate(withDuration: 0.3) { self.cover.alpha = 0 } completion: { _ in self.cover.isHidden = true }
        case "view":
            lightStatusBar = body["lightStatusBar"] as? Bool ?? true
            webView.scrollView.bounces = body["bounces"] as? Bool ?? false
            setNeedsStatusBarAppearanceUpdate()
        case "haptic":
            UISelectionFeedbackGenerator().selectionChanged()
        case "share":
            share(body)
        case "locate":
            do {
                let c = try await location.current().coordinate
                return ["lat": c.latitude, "lng": c.longitude]
            } catch {
                return ["error": (error as? LocationProvider.Failure ?? .unavailable).rawValue]
            }
        case "settings":
            if let url = URL(string: UIApplication.openSettingsURLString) { await UIApplication.shared.open(url) }
        default:
            break
        }
        return nil
    }

    /// The link points to the website, so it also opens for people without the app.
    private func share(_ body: [String: Any]) {
        let query = (body["search"] as? String ?? "").drop { $0 == "?" }
        guard let base = Server.url(path: "/", query: query.isEmpty ? nil : String(query)),
              let url = URL(string: base.absoluteString + "#karte") else { return }
        let sheet = UIActivityViewController(activityItems: [body["text"] as? String ?? "Arvolt", url],
                                             applicationActivities: nil)
        sheet.popoverPresentationController?.sourceView = view         // iPad
        sheet.popoverPresentationController?.sourceRect = CGRect(x: view.bounds.midX, y: view.bounds.midY, width: 1, height: 1)
        sheet.popoverPresentationController?.permittedArrowDirections = []
        present(sheet, animated: true)
    }
}

/// WKUserContentController keeps its handler alive; this avoids the retain cycle.
private final class MessageProxy: NSObject, WKScriptMessageHandlerWithReply {
    weak var owner: MainViewController?
    init(_ owner: MainViewController) { self.owner = owner }

    @MainActor
    func userContentController(_ controller: WKUserContentController,
                               didReceive message: WKScriptMessage) async -> (Any?, String?) {
        guard let body = message.body as? [String: Any] else { return (nil, "bad message") }
        return (await owner?.handle(body) ?? NSNull(), nil)
    }
}

// MARK: - Links

extension MainViewController: WKNavigationDelegate, WKUIDelegate {
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let url = action.request.url else { return .cancel }
        if url.scheme == AppSchemeHandler.scheme {
            guard url.pathExtension == "html", url.lastPathComponent != "index.html" else { return .allow }
            showPage(url)                                              // Impressum, Datenschutz
            return .cancel
        }
        if action.targetFrame?.isMainFrame == false { return .allow }
        openExternal(url)
        return .cancel
    }

    /// target="_blank"
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url {
            if url.scheme == AppSchemeHandler.scheme { showPage(url) } else { openExternal(url) }
        }
        return nil
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        webView.reload()
    }

    private func showPage(_ url: URL) {
        guard presentedViewController == nil else { return }
        present(UINavigationController(rootViewController: PageViewController(url: url)), animated: true)
    }

    private func openExternal(_ url: URL) { ExternalLink.open(url, from: self) }
}

enum ExternalLink {
    @MainActor
    static func open(_ url: URL, from controller: UIViewController) {
        if ["http", "https"].contains(url.scheme) {
            controller.present(SFSafariViewController(url: url), animated: true)
        } else if ["mailto", "tel"].contains(url.scheme) {
            UIApplication.shared.open(url)
        }
    }
}

/// Impressum and Datenschutz in a sheet, so the map keeps its state underneath.
final class PageViewController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    private let url: URL
    init(url: URL) { self.url = url; super.init(nibName: nil, bundle: nil) }
    required init?(coder: NSCoder) { fatalError() }

    override func loadView() {
        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(AppSchemeHandler(), forURLScheme: AppSchemeHandler.scheme)
        let css = "document.head.insertAdjacentHTML('beforeend','<style>.site-header,.legal-back{display:none}</style>')"
        config.userContentController.addUserScript(
            WKUserScript(source: css, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        let web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        view = web
        title = url.lastPathComponent.hasPrefix("impressum") ? "Impressum" : "Datenschutz"
        navigationItem.rightBarButtonItem = UIBarButtonItem(systemItem: .done, primaryAction: UIAction { [weak self] _ in
            self?.dismiss(animated: true)
        })
        web.load(URLRequest(url: url))
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let target = action.request.url else { return .cancel }
        if target.scheme != AppSchemeHandler.scheme {
            ExternalLink.open(target, from: self)
            return .cancel
        }
        if target.path.isEmpty || target.path == "/" || target.lastPathComponent == "index.html" {
            dismiss(animated: true)                                    // back to the app
            return .cancel
        }
        return .allow
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let target = action.request.url {
            if target.scheme == AppSchemeHandler.scheme { webView.load(action.request) }
            else { ExternalLink.open(target, from: self) }
        }
        return nil
    }
}
