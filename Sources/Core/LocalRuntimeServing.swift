import Foundation

enum LocalReceiptCheck: Equatable {
    case idle
    case checking
    case verified(Date)
    case unconfirmed(String)
}

/// Values returned by local-only maintenance operations. No backend error text is surfaced.
enum LocalJSONValue: Codable, Equatable, Sendable {
    case object([String: LocalJSONValue]), array([LocalJSONValue]), string(String)
    case number(Double), bool(Bool), null

    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer()
        if value.decodeNil() { self = .null }
        else if let decoded = try? value.decode(Bool.self) { self = .bool(decoded) }
        else if let decoded = try? value.decode(String.self) { self = .string(decoded) }
        else if let decoded = try? value.decode(Double.self) { self = .number(decoded) }
        else if let decoded = try? value.decode([String: LocalJSONValue].self) { self = .object(decoded) }
        else { self = .array(try value.decode([LocalJSONValue].self)) }
    }

    func encode(to encoder: Encoder) throws {
        var value = encoder.singleValueContainer()
        switch self {
        case .object(let item): try value.encode(item)
        case .array(let item): try value.encode(item)
        case .string(let item): try value.encode(item)
        case .number(let item): try value.encode(item)
        case .bool(let item): try value.encode(item)
        case .null: try value.encodeNil()
        }
    }

    var stringValue: String? { if case .string(let value) = self { return value }; return nil }
    var boolValue: Bool? { if case .bool(let value) = self { return value }; return nil }
    var numberValue: Double? { if case .number(let value) = self { return value }; return nil }
}

struct LocalOperationResult: Decodable, Equatable, Sendable {
    let values: [String: LocalJSONValue]
    var ok: Bool? { values["ok"]?.boolValue }
    var code: String? { values["code"]?.stringValue }
    var message: String? { values["message"]?.stringValue }

    init(from decoder: Decoder) throws {
        values = try decoder.singleValueContainer().decode([String: LocalJSONValue].self)
    }
}

/// Optional desktop-only maintenance capability. Mobile never receives this adapter.
protocol LocalRuntimeServing: CloudServing {
    func close()
    func selftest() async throws -> LocalOperationResult
    func clear() async throws -> LocalOperationResult
}

enum LocalRuntimeFactory {
    static func make() throws -> any CloudServing {
        #if os(macOS)
        return try LocalWeChatClient()
        #else
        throw CloudFailure.server("local_runtime_unavailable")
        #endif
    }
}
