import AuthenticationServices
import ReefCore
import SwiftUI

@MainActor
final class SignInModel: NSObject, ObservableObject, ASWebAuthenticationPresentationContextProviding
{
  @Published var person: NativePerson?
  @Published var busy = false
  @Published var message: String?
  private var browser: ASWebAuthenticationSession?
  private let session: NativeSession

  override init() {
    let origin = try! ServiceOrigin("https://reefwith.me")
    let group = Bundle.main.object(forInfoDictionaryKey: "ReefKeychainAccessGroup") as? String
    let store = KeychainCredentialStore(origin: origin, accessGroup: group)
    session = NativeSession(origin: origin, store: store)
    super.init()
  }

  func restore() async {
    guard !busy else { return }
    busy = true
    defer { busy = false }
    do {
      person = try await session.restore()
      message = nil
    } catch { show(error) }
  }

  func signIn() async {
    guard !busy else { return }
    busy = true
    message = nil
    defer {
      busy = false
      browser = nil
    }
    do {
      let pending = try await session.beginSignIn()
      let callback = try await authenticate(at: pending.authorizationURL)
      person = try await session.finishSignIn(pending, callback: callback)
    } catch {
      await session.cancelSignIn()
      show(error)
    }
  }

  private func authenticate(at url: URL) async throws -> URL {
    try await withCheckedThrowingContinuation { continuation in
      let auth = ASWebAuthenticationSession(url: url, callbackURLScheme: SignInProof.callbackScheme)
      { callback, error in
        if let callback {
          continuation.resume(returning: callback)
        } else {
          continuation.resume(throwing: error ?? NativeSignInError.cancelled)
        }
      }
      auth.presentationContextProvider = self
      // Show which account is signing in rather than silently adopting a browser account.
      auth.prefersEphemeralWebBrowserSession = true
      browser = auth
      if !auth.start() { continuation.resume(throwing: NativeSignInError.serviceUnavailable) }
    }
  }

  func signOut() async {
    guard !busy else { return }
    busy = true
    defer { busy = false }
    do {
      let revoked = try await session.signOut()
      person = nil
      message =
        revoked
        ? nil
        : "Signed out on this iPhone. Reef could not confirm revocation. You can revoke this device in web Settings."
    } catch { show(error) }
  }

  private func show(_ error: Error) {
    if let native = error as? NativeSignInError {
      switch native {
      case .signedOut:
        person = nil
        message = "Your device access has ended. Sign in again."
      case .cancelled: message = nil
      default: message = "Sign-in did not finish. Please try again."
      }
    } else if let auth = error as? ASWebAuthenticationSessionError, auth.code == .canceledLogin {
      message = nil
    } else if error is URLError {
      message = "Reef could not connect. Your saved sign-in is kept. Try again when you’re online."
    } else if error is KeychainCredentialStore.Failure {
      message = "Unlock your iPhone to use its saved sign-in, then try again."
    } else {
      message = "Reef could not complete this request. Please try again."
    }
  }

  func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
    UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
      .flatMap(\.windows).first(where: \.isKeyWindow) ?? ASPresentationAnchor()
  }
}
