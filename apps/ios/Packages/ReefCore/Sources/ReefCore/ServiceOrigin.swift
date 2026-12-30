import Foundation

/// Validated origin shared by the app and extension. Contains no credentials.
public struct ServiceOrigin: Sendable, Equatable {
    public let url: URL

    public enum ValidationError: Error { case invalidOrigin }

    public init(_ value: String) throws {
        guard let parts = URLComponents(string: value),
              parts.scheme == "https", let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil,
              parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/",
              let url = parts.url else {
            throw ValidationError.invalidOrigin
        }
        self.url = url
    }
}
