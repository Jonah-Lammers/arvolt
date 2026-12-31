import Foundation

/// Address of the Arvolt backend.  The default comes from the build setting
/// ARVOLT_SERVER_URL; debug builds can override it on the "no connection" screen.
enum Server {
    private static let overrideKey = "serverURL"

    static var baseURL: URL {
        #if DEBUG
        if let text = UserDefaults.standard.string(forKey: overrideKey), let url = parse(text) { return url }
        #endif
        let text = Bundle.main.object(forInfoDictionaryKey: "ArvoltServerURL") as? String ?? ""
        return parse(text) ?? URL(string: "https://arvolt.de")!
    }

    static func setOverride(_ text: String) -> Bool {
        guard let url = parse(text) else { return false }
        UserDefaults.standard.set(url.absoluteString, forKey: overrideKey)
        return true
    }

    /// "mac.local:8000" → http://mac.local:8000
    private static func parse(_ text: String) -> URL? {
        var text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        while text.hasSuffix("/") { text.removeLast() }
        if !text.contains("://") { text = "http://" + text }
        guard let url = URL(string: text), ["http", "https"].contains(url.scheme), url.host != nil else { return nil }
        return url
    }

    /// `path` and `query` must already be percent-encoded.
    static func url(path: String, query: String?) -> URL? {
        var parts = URLComponents(url: baseURL, resolvingAgainstBaseURL: false)
        parts?.percentEncodedPath = path
        parts?.percentEncodedQuery = query
        return parts?.url
    }

    static func isReachable() async -> Bool {
        guard let url = url(path: "/api/health", query: nil) else { return false }
        let request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 8)
        guard let (_, response) = try? await URLSession.shared.data(for: request) else { return false }
        return (response as? HTTPURLResponse)?.statusCode == 200
    }
}
