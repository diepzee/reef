import SwiftUI
import ReefCore

@main
struct ReefApp: App {
    var body: some Scene {
        WindowGroup {
            NavigationStack {
                ContentUnavailableView("reef", systemImage: "tray", description: Text("Your notes and files, together."))
                    .navigationTitle("reef")
                    .accessibilityIdentifier("reef.foundation")
            }
        }
    }
}
