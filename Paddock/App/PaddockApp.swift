import SwiftUI
import SwiftData

@main
struct PaddockApp: App {
    var body: some Scene {
        WindowGroup { LibraryView() }
            .modelContainer(for: Garage.self, inMemory: ProcessInfo.processInfo.arguments.contains("-ephemeral-edition"))
    }
}

#Preview {
    LibraryView().modelContainer(for: Garage.self, inMemory: true)
}

struct LibraryView: View {
    @Environment(\.modelContext) private var context
    @State private var store = PaddockStore()
    @State private var attempt = 0

    var body: some View {
        Group {
            if let garage = store.garage {
                PaddockHome(events: store.events, garage: garage)
                    .preferredColorScheme(Appearance(rawValue: garage.appearance)?.scheme)
            } else if let message = store.errorMessage {
                ContentUnavailableView {
                    Label("无法打开围场", systemImage: "flag.checkered")
                } description: {
                    Text(message)
                } actions: {
                    Button("重试") { attempt += 1 }
                }
            } else {
                ProgressView("正在读取围场")
            }
        }
        .task(id: attempt) {
            await store.load(in: context, from: MockFlowTracerClient(anchor: .now))
        }
    }
}
