import CryptoKit
import Foundation
import Security

public enum NativeSignInError: Error, Sendable, Equatable {
  case invalidCallback, invalidResponse, signedOut, cancelled, serviceUnavailable,
    secureStorageUnavailable
}

public struct SignInProof: Sendable, CustomStringConvertible {
  public static let callbackScheme = "me.reefwith.ios.development"
  let verifier: String
  public let state: String
  public let challenge: String
  public var description: String { "SignInProof(redacted)" }

  public init() throws {
    func random() throws -> String {
      var bytes = [UInt8](repeating: 0, count: 32)
      guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else {
        throw NativeSignInError.secureStorageUnavailable
      }
      return Data(bytes).base64URLEncoded()
    }
    verifier = try random()
    state = try random()
    challenge = Data(SHA256.hash(data: Data(verifier.utf8))).base64URLEncoded()
  }

  public func validateCallback(_ url: URL) throws {
    guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
      parts.scheme == Self.callbackScheme, parts.host == "sign-in", parts.path.isEmpty,
      parts.user == nil, parts.password == nil, parts.port == nil, parts.fragment == nil,
      parts.queryItems == [URLQueryItem(name: "state", value: state)]
    else {
      throw NativeSignInError.invalidCallback
    }
  }
}

extension Data {
  fileprivate func base64URLEncoded() -> String {
    base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(
      of: "/", with: "_"
    ).replacingOccurrences(of: "=", with: "")
  }
}

public struct PendingSignIn: Sendable {
  public let authorizationURL: URL
  let request: String
  let proof: SignInProof
  let generation: Int
}

public struct NativePerson: Codable, Sendable, Equatable {
  public let personID: String
  public let email: String
  public let displayName: String
  enum CodingKeys: String, CodingKey {
    case personID = "person_id"
    case email
    case displayName = "display_name"
  }
}

public struct NativeHTTPResponse: Sendable {
  public let data: Data
  public let status: Int
  public init(data: Data, status: Int) {
    self.data = data
    self.status = status
  }
}
public protocol NativeTransport: Sendable {
  func send(_ request: URLRequest) async throws -> NativeHTTPResponse
}

/// No cookies, shared caches or redirects carrying Authorization to another URL.
public final class NativeURLTransport: NSObject, NativeTransport, URLSessionTaskDelegate,
  @unchecked Sendable
{
  public override init() { super.init() }
  public func send(_ request: URLRequest) async throws -> NativeHTTPResponse {
    let config = URLSessionConfiguration.ephemeral
    config.httpCookieStorage = nil
    config.httpShouldSetCookies = false
    config.urlCache = nil
    let session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
    defer { session.finishTasksAndInvalidate() }
    let (data, response) = try await session.data(for: request)
    guard let http = response as? HTTPURLResponse else { throw NativeSignInError.invalidResponse }
    return NativeHTTPResponse(data: data, status: http.statusCode)
  }
  public func urlSession(
    _ session: URLSession, task: URLSessionTask,
    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
    completionHandler: @escaping @Sendable (URLRequest?) -> Void
  ) {
    completionHandler(nil)
  }
}

private struct TokenResponse: Decodable {
  let access_token: String, refresh_token: String, token_type: String, device_id: String
  let expires_in: Int, refresh_expires_in: Int
  func credentials(now: Date) throws -> NativeCredentials {
    guard token_type == "Bearer", access_token.hasPrefix("reef_native_v1."),
      refresh_token.hasPrefix("reef_native_v1."),
      !access_token.contains(where: { $0.isWhitespace }),
      !refresh_token.contains(where: { $0.isWhitespace }),
      (1...900).contains(expires_in), (1...7_776_000).contains(refresh_expires_in),
      UUID(uuidString: device_id) != nil
    else { throw NativeSignInError.invalidResponse }
    return NativeCredentials(
      accessToken: access_token, refreshToken: refresh_token,
      accessExpiresAt: now.addingTimeInterval(Double(expires_in)),
      refreshExpiresAt: now.addingTimeInterval(Double(refresh_expires_in)), deviceID: device_id)
  }
}

public actor NativeSession {
  private let origin: ServiceOrigin
  private let store: any CredentialStore
  private let transport: any NativeTransport
  private let clock: @Sendable () -> Date
  private var value: NativeCredentials?
  private var generation = 0

  public init(
    origin: ServiceOrigin, store: any CredentialStore,
    transport: any NativeTransport = NativeURLTransport(),
    clock: @escaping @Sendable () -> Date = { Date() }
  ) {
    self.origin = origin
    self.store = store
    self.transport = transport
    self.clock = clock
  }

  private func send(
    _ path: String, method: String = "POST", token: String? = nil, body: [String: String]? = nil
  ) async throws -> Data {
    var request = URLRequest(url: origin.url.appending(path: "api/native/v1/" + path))
    request.httpMethod = method
    request.timeoutInterval = 30
    request.setValue("application/json", forHTTPHeaderField: "Accept")
    if let token { request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization") }
    if let body {
      request.httpBody = try JSONEncoder().encode(body)
      request.setValue("application/json", forHTTPHeaderField: "Content-Type")
    }
    let response = try await transport.send(request)
    if response.status == 401 { throw NativeSignInError.signedOut }
    if response.status >= 500 { throw NativeSignInError.serviceUnavailable }
    guard response.status == 200 else { throw NativeSignInError.invalidResponse }
    return response.data
  }

  public func beginSignIn() async throws -> PendingSignIn {
    generation += 1
    let epoch = generation
    let proof = try SignInProof()
    let data = try await send(
      "sign-in", body: ["state": proof.state, "challenge": proof.challenge])
    struct Start: Decodable {
      let request: String
      let authorization_url: URL
    }
    let start = try JSONDecoder().decode(Start.self, from: data)
    let parts = URLComponents(url: start.authorization_url, resolvingAgainstBaseURL: false)
    guard let parts, parts.scheme == origin.url.scheme, parts.host == origin.url.host,
      parts.port == origin.url.port,
      parts.user == nil, parts.password == nil, parts.fragment == nil,
      parts.path == "/app/native-connect",
      parts.queryItems == [URLQueryItem(name: "request", value: start.request)]
    else { throw NativeSignInError.invalidResponse }
    guard generation == epoch else { throw NativeSignInError.cancelled }
    return PendingSignIn(
      authorizationURL: start.authorization_url, request: start.request, proof: proof,
      generation: epoch)
  }

  public func finishSignIn(_ pending: PendingSignIn, callback: URL) async throws -> NativePerson {
    try pending.proof.validateCallback(callback)
    let epoch = pending.generation
    guard generation == epoch else { throw NativeSignInError.cancelled }
    let data = try await send(
      "token", body: ["request": pending.request, "verifier": pending.proof.verifier])
    let next = try JSONDecoder().decode(TokenResponse.self, from: data).credentials(now: clock())
    guard generation == epoch else { throw NativeSignInError.cancelled }
    try store.save(next)
    value = next
    return try await currentPerson()
  }

  public func cancelSignIn() { generation += 1 }

  public func restore() async throws -> NativePerson? {
    value = try store.load()
    guard value != nil else { return nil }
    return try await currentPerson()
  }

  public func currentPerson() async throws -> NativePerson {
    guard let current = value else { throw NativeSignInError.signedOut }
    let epoch = generation
    do {
      if current.refreshExpiresAt <= clock() { throw NativeSignInError.signedOut }
      if current.accessExpiresAt <= clock().addingTimeInterval(30) { try await renew(epoch: epoch) }
      guard let access = value?.accessToken else { throw NativeSignInError.signedOut }
      let data: Data
      do { data = try await send("me", method: "GET", token: access) } catch NativeSignInError
        .signedOut
      {
        try await renew(epoch: epoch)
        guard let renewed = value?.accessToken else { throw NativeSignInError.signedOut }
        data = try await send("me", method: "GET", token: renewed)
      }
      guard generation == epoch else { throw NativeSignInError.cancelled }
      return try JSONDecoder().decode(NativePerson.self, from: data)
    } catch NativeSignInError.signedOut {
      guard generation == epoch else { throw NativeSignInError.cancelled }
      value = nil
      try store.clear()
      throw NativeSignInError.signedOut
    }
  }

  private func renew(epoch: Int) async throws {
    guard let refresh = value?.refreshToken else { throw NativeSignInError.signedOut }
    let data = try await send("refresh", token: refresh)
    let next = try JSONDecoder().decode(TokenResponse.self, from: data).credentials(now: clock())
    guard generation == epoch else { throw NativeSignInError.cancelled }
    try store.save(next)
    value = next
  }

  /// False means local credentials were removed but server revocation could not be confirmed.
  public func signOut() async throws -> Bool {
    let previous = value
    generation += 1
    value = nil
    try store.clear()
    guard let previous else { return true }
    do {
      _ = try await send("logout", token: previous.refreshToken)
      return true
    } catch NativeSignInError.signedOut { return true } catch { return false }
  }
}
