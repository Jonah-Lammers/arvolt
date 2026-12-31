import SwiftUI

/// Shown instead of the web app while the backend cannot be reached.
struct OfflineView: View {
    let retry: () async -> Void
    @State private var busy = false
    #if DEBUG
    @State private var address = Server.baseURL.absoluteString
    #endif

    var body: some View {
        VStack(spacing: 16) {
            Image(systemName: "wifi.slash").font(.largeTitle).foregroundStyle(.secondary)
            Text("Keine Verbindung").font(.title2.bold())
            Text("Arvolt braucht Internet, um Karten und Flurstücke zu laden.")
                .multilineTextAlignment(.center).foregroundStyle(.secondary)
            #if DEBUG
            TextField("Serveradresse", text: $address)
                .textFieldStyle(.roundedBorder)
                .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
            Text("Nur im Testbetrieb: Adresse des Arvolt-Servers, z. B. http://mein-mac.local:8000")
                .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            #endif
            Button {
                #if DEBUG
                guard Server.setOverride(address) else { return }
                #endif
                busy = true
                Task { await retry(); busy = false }
            } label: {
                Text(busy ? "Verbinde …" : "Erneut versuchen").frame(maxWidth: .infinity).padding(.vertical, 6)
            }
            .buttonStyle(.borderedProminent).disabled(busy)
        }
        .padding(32).frame(maxWidth: 420)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color(.systemBackground))
    }
}
