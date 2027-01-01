import Foundation
import Testing

@testable import ReefCore

private final class MemoryCredentials: CredentialStore, @unchecked Sendable {
  private let lock = NSLock()
  private var value: NativeCredentials?
  init(_ value: NativeCredentials? = nil) { self.value = value }
  func load() -> NativeCredentials? { lock.withLock { value } }
  func save(_ value: NativeCredentials) { lock.withLock { self.value = value } }
  func clear() { lock.withLock { value = nil } }
}

private actor StubTransport: NativeTransport {
  var requests: [URLRequest] = []
  let handler: @Sendable (URLRequest) async throws -> NativeHTTPResponse
  init(_ handler: @escaping @Sendable (URLRequest) async throws -> NativeHTTPResponse) {
    self.handler = handler
  }
  func send(_ request: URLRequest) async throws -> NativeHTTPResponse {
    requests.append(request)
    return try await handler(request)
  }
}

private func fixture(_ key: String) throws -> Data {
  var root = URL(fileURLWithPath: #filePath)
  for _ in 0..<7 { root.deleteLastPathComponent() }
  let file = root.appending(path: "contracts/http/fixtures/native-v1.json")
  let json = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as! [String: Any]
  return try JSONSerialization.data(withJSONObject: json[key]!)
}
private let now = Date(timeIntervalSince1970: 1_800_000_000)
private func stored(expired: Bool = false) -> NativeCredentials {
  NativeCredentials(
    accessToken: "reef_native_v1.synthetic-access",
    refreshToken: "reef_native_v1.synthetic-refresh",
    accessExpiresAt: now.addingTimeInterval(expired ? -1 : 900),
    refreshExpiresAt: now.addingTimeInterval(3600), deviceID: "00000000-0000-4000-8000-000000000001"
  )
}
private func client(_ store: MemoryCredentials, _ transport: StubTransport) throws -> NativeSession
{
  NativeSession(
    origin: try ServiceOrigin("https://reef.example"), store: store, transport: transport,
    clock: { now })
}

@Test func relaunchLoadsCredentialAndPersonFromContract() async throws {
  let store = MemoryCredentials(stored())
  let transport = StubTransport { request in
    #expect(request.url?.absoluteString == "https://reef.example/api/native/v1/me")
    #expect(
      request.value(forHTTPHeaderField: "Authorization") == "Bearer reef_native_v1.synthetic-access"
    )
    #expect(request.value(forHTTPHeaderField: "Cookie") == nil)
    return NativeHTTPResponse(data: try fixture("person"), status: 200)
  }
  for _ in 0..<2 {
    let session = try client(store, transport)
    #expect(try await session.restore()?.displayName == "Alex")
  }
}

@Test func expiredAccessRenewsAndPersistsContract() async throws {
  let store = MemoryCredentials(stored(expired: true))
  let transport = StubTransport { request in
    if request.url!.path.hasSuffix("refresh") {
      #expect(
        request.value(forHTTPHeaderField: "Authorization")
          == "Bearer reef_native_v1.synthetic-refresh")
      return NativeHTTPResponse(data: try fixture("token"), status: 200)
    }
    return NativeHTTPResponse(data: try fixture("person"), status: 200)
  }
  #expect(try await client(store, transport).restore()?.email == "alex@example.test")
  #expect(store.load()?.accessToken == "reef_native_v1.synthetic-access-not-a-credential")
  #expect(await transport.requests.count == 2)
}

@Test func revocationClearsKeychainButOfflineDoesNot() async throws {
  let store = MemoryCredentials(stored())
  let offline = StubTransport { _ in throw URLError(.notConnectedToInternet) }
  await #expect(throws: URLError.self) { try await client(store, offline).restore() }
  #expect(store.load() != nil)
  let revoked = StubTransport { _ in
    NativeHTTPResponse(data: try fixture("unauthenticated"), status: 401)
  }
  await #expect(throws: NativeSignInError.signedOut) { try await client(store, revoked).restore() }
  #expect(store.load() == nil)
}

@Test func temporaryServerFailurePreservesCredentials() async throws {
  let store = MemoryCredentials(stored())
  let transport = StubTransport { _ in NativeHTTPResponse(data: Data(), status: 503) }
  await #expect(throws: NativeSignInError.serviceUnavailable) {
    try await client(store, transport).restore()
  }
  #expect(store.load() != nil)
}

@Test func offlineSignOutIsExplicitAndClearsLocalCredential() async throws {
  let store = MemoryCredentials(stored())
  let transport = StubTransport { _ in throw URLError(.notConnectedToInternet) }
  let session = try client(store, transport)
  _ = try? await session.restore()
  #expect(try await session.signOut() == false)
  #expect(store.load() == nil)
}

@Test func callbackChecksEveryPartAndCarriesNoCredential() throws {
  let proof = try SignInProof()
  let valid = "\(SignInProof.callbackScheme)://sign-in?state=\(proof.state)"
  try proof.validateCallback(URL(string: valid)!)
  for bad in [
    valid + "&code=secret", valid + "#extra",
    valid.replacingOccurrences(of: "sign-in", with: "elsewhere"),
    valid.replacingOccurrences(of: proof.state, with: "wrong"),
    valid.replacingOccurrences(of: "://", with: "://user@"), "https://sign-in?state=\(proof.state)",
  ] {
    #expect(throws: NativeSignInError.invalidCallback) {
      try proof.validateCallback(URL(string: bad)!)
    }
  }
  #expect(proof.challenge.count == 43)
  #expect(!String(describing: proof).contains(proof.verifier))
  #expect(!String(reflecting: stored()).contains(stored().accessToken))
}

@Test func systemBrowserHandoffUsesPostProofAndHonoursCancellation() async throws {
  let transport = StubTransport { request in
    if request.url!.path.hasSuffix("sign-in") {
      let data = Data(
        #"{"request":"public-request","authorization_url":"https://reef.example/app/native-connect?request=public-request"}"#
          .utf8)
      return NativeHTTPResponse(data: data, status: 200)
    }
    return NativeHTTPResponse(
      data: try fixture(request.url!.path.hasSuffix("token") ? "token" : "person"), status: 200)
  }
  let store = MemoryCredentials()
  let session = try client(store, transport)
  let pending = try await session.beginSignIn()
  #expect(!pending.authorizationURL.absoluteString.contains(pending.proof.verifier))
  let callback = URL(
    string: "\(SignInProof.callbackScheme)://sign-in?state=\(pending.proof.state)")!
  #expect(try await session.finishSignIn(pending, callback: callback).displayName == "Alex")
  let requests = await transport.requests
  let body = try JSONSerialization.jsonObject(with: requests[1].httpBody!) as! [String: String]
  #expect(body["verifier"] == pending.proof.verifier)
  #expect(requests[1].url?.query == nil)
  let cancelled = try await session.beginSignIn()
  await session.cancelSignIn()
  let late = URL(string: "\(SignInProof.callbackScheme)://sign-in?state=\(cancelled.proof.state)")!
  await #expect(throws: NativeSignInError.cancelled) {
    try await session.finishSignIn(cancelled, callback: late)
  }
}

@Test func refusesAuthorizationURLOnAnotherOrigin() async throws {
  let transport = StubTransport { _ in
    NativeHTTPResponse(
      data: Data(
        #"{"request":"public-request","authorization_url":"https://other.example/app/native-connect?request=public-request"}"#
          .utf8), status: 200)
  }
  await #expect(throws: NativeSignInError.invalidResponse) {
    try await client(MemoryCredentials(), transport).beginSignIn()
  }
}

private actor DelayedRefresh: NativeTransport {
  var started = false
  var waiting: CheckedContinuation<Void, Never>?
  var response: CheckedContinuation<NativeHTTPResponse, Error>?
  func send(_ request: URLRequest) async throws -> NativeHTTPResponse {
    if request.url!.path.hasSuffix("logout") {
      return NativeHTTPResponse(data: Data("{}".utf8), status: 200)
    }
    started = true
    waiting?.resume()
    waiting = nil
    return try await withCheckedThrowingContinuation { response = $0 }
  }
  func waitUntilStarted() async {
    if started { return }
    await withCheckedContinuation { waiting = $0 }
  }
  func finish() throws {
    response?.resume(returning: NativeHTTPResponse(data: try fixture("token"), status: 200))
    response = nil
  }
}

@Test func lateRefreshCannotRestoreSignedOutCredentials() async throws {
  let store = MemoryCredentials(stored(expired: true))
  let transport = DelayedRefresh()
  let session = NativeSession(
    origin: try ServiceOrigin("https://reef.example"), store: store, transport: transport,
    clock: { now })
  let pending = Task { try await session.restore() }
  await transport.waitUntilStarted()
  #expect(try await session.signOut())
  try await transport.finish()
  await #expect(throws: NativeSignInError.cancelled) { try await pending.value }
  #expect(store.load() == nil)
}
