import SwiftUI
import WatchKit

/// Two buttons that change the MOVA slides. Each press publishes one word to
/// https://ntfy.sh/<topic>; the slides opened with ?remote=<topic> obey it
/// (docs/pitch/pitch.js, docs/pitch/REMOTE.md).
struct RemoteView: View {
    @State private var status = ""
    @State private var failed = false
    @State private var busy = false

    private let topic = Bundle.main.object(forInfoDictionaryKey: "MOVARemoteTopic") as? String ?? ""

    var body: some View {
        VStack(spacing: 6) {
            Button { send("next") } label: {
                Label("Напред", systemImage: "chevron.right")
                    .font(.title3.bold())
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            .tint(.cyan)
            .accessibilityHint("Следващ слайд")

            Button { send("prev") } label: {
                Label("Назад", systemImage: "chevron.left")
                    .frame(maxWidth: .infinity)
            }
            .accessibilityHint("Предишен слайд")

            Text(topic.isEmpty ? "Няма тема: виж README" : status)
                .font(.footnote)
                .foregroundStyle(failed || topic.isEmpty ? .red : .secondary)
                .lineLimit(1)
        }
        .disabled(busy || topic.isEmpty)
    }

    private func send(_ word: String) {
        busy = true
        Task {
            let ok = await Publisher.publish(word, topic: topic)
            failed = !ok
            status = ok ? (word == "next" ? "→ изпратено" : "← изпратено") : "Няма връзка"
            WKInterfaceDevice.current().play(ok ? .click : .failure)
            busy = false
        }
    }
}

enum Publisher {
    /// POSTs the word to ntfy.sh. True only on HTTP 200: the slides then get it in about a second.
    static func publish(_ word: String, topic: String) async -> Bool {
        guard let url = URL(string: "https://ntfy.sh/\(topic)") else { return false }
        var request = URLRequest(url: url, timeoutInterval: 5)
        request.httpMethod = "POST"
        request.httpBody = Data(word.utf8)
        do {
            let (_, response) = try await URLSession.shared.data(for: request)
            return (response as? HTTPURLResponse)?.statusCode == 200
        } catch {
            return false
        }
    }
}
