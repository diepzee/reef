import ReefCore
import SwiftUI

@main
struct ReefApp: App {
  @StateObject private var signIn = SignInModel()

  var body: some Scene {
    WindowGroup {
      NavigationStack {
        VStack(spacing: 24) {
          Spacer()
          Image(systemName: "tray").font(.system(size: 48)).foregroundStyle(.secondary)
            .accessibilityHidden(true)
          Text("Your notes and files, together.").font(.title2).multilineTextAlignment(.center)
          if let person = signIn.person {
            Text("Signed in as \(person.displayName)").font(.headline)
            Text(person.email).foregroundStyle(.secondary)
            Text("Your account is connected. Browsing and sharing are coming next.")
              .foregroundStyle(.secondary).multilineTextAlignment(.center)
            Button("Sign out") { Task { await signIn.signOut() } }
          } else {
            Button("Sign in") { Task { await signIn.signIn() } }
              .buttonStyle(.borderedProminent).controlSize(.large)
          }
          if signIn.busy { ProgressView("Connecting…") }
          if let message = signIn.message {
            Text(message).multilineTextAlignment(.center).accessibilityIdentifier("sign-in-status")
            Button("Try again") { Task { await signIn.restore() } }
          }
          Spacer()
        }
        .padding(24)
        .disabled(signIn.busy)
        .navigationTitle("reef")
        .task { await signIn.restore() }
      }
    }
  }
}
