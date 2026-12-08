// Generated from the isolated Python Controller's actual snapshot fixture.
import XCTest
@testable import ZhiliaoMobile

final class CicadaContractTests: XCTestCase {
    @MainActor
    func testNativeChronologicalOrderAndSnapshotSequenceSurviveClockReversal() async throws {
        let first = CicadaCard(id: "older", peer: "p1", contactName: "模拟甲", incoming: "第一条",
                               candidates: [CicadaCandidate(id: "c1", messages: ["收到"])], selectedID: "c1",
                               state: "ready", revision: 1, deadline: 103, chosenMessages: [], error: "")
        var second = first; second.id = "newer"; second.peer = "p2"; second.incoming = "第二条"
        let olderFeedback = CicadaFeedback(id: "feedback-older", peer: "p1", tag: "not_me", rewrite: ["以前的说法"],
                                           scope: "peer", approved: true, createdAt: 80, revision: 1)
        var newerFeedback = olderFeedback; newerFeedback.id = "feedback-newer"; newerFeedback.createdAt = 90
        let original = CicadaSnapshot(items: [first, second], feedback: [olderFeedback, newerFeedback],
                                      serverTime: 100, windowSeconds: 3, running: true, snapshotRevision: 1)
        let remote = NativeSnapshotFixture(value: original)
        let suite = "zhiliao-native-snapshot-contract-" + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let model = CicadaModel(defaults: defaults, automatic: false)
        model.useCloud(remote, running: true, local: true)
        await model.refresh()
        XCTAssertEqual(model.cards.map(\.id), ["older", "newer"], "CardStore already supplies oldest-first records.")
        XCTAssertEqual(model.feedback.map(\.id), ["feedback-older", "feedback-newer"])

        second.state = "editing"; second.revision = 2; second.deadline = nil
        let latest = CicadaSnapshot(items: [second], feedback: [], serverTime: 90,
                                    windowSeconds: 3, running: false, snapshotRevision: 2)
        await remote.replace(latest)
        await model.refresh()
        XCTAssertEqual(model.cards.map(\.id), ["newer"])
        XCTAssertEqual(model.cards.first?.state, "editing")
        XCTAssertTrue(model.feedback.isEmpty, "A newer sequenced snapshot can authoritatively remove feedback.")
        XCTAssertFalse(model.running, "A clock correction must not discard a newer stopped observation.")

        var delayed = original; delayed.serverTime = 1_000
        await remote.replace(delayed)
        await model.refresh()
        XCTAssertEqual(model.cards.map(\.id), ["newer"])
        XCTAssertTrue(model.feedback.isEmpty)
        XCTAssertFalse(model.running)

        var invalid = latest; invalid.snapshotRevision = 0
        await remote.replace(invalid)
        await model.refresh()
        XCTAssertNotNil(model.notice)
        XCTAssertEqual(model.cards.map(\.id), ["newer"])
        model.useDemo()
    }

    func testPythonControllerSnapshotDecodesWithoutRenamingOrDroppingMessageParts() throws {
        let payload = #"""
{
  "items": [
    {
      "id": "m2",
      "peer": "wxid_b",
      "incoming": "猫躺我包里了",
      "selected_id": "c1",
      "state": "ready",
      "revision": 1,
      "deadline": 1795242687.585109,
      "error": "",
      "contact_name": "同名好友",
      "candidates": [
        {
          "id": "c1",
          "messages": [
            "这猫真会挑地方",
            "把你包当窝了"
          ]
        },
        {
          "id": "c2",
          "messages": [
            "后来咋拿回来的"
          ]
        },
        {
          "id": "c3",
          "messages": [
            "还赖着不走是吧"
          ]
        }
      ],
      "chosen_messages": []
    },
    {
      "id": "m1",
      "peer": "wxid_a",
      "incoming": "猫躺我包里了",
      "selected_id": "c2",
      "state": "sent",
      "revision": 3,
      "deadline": null,
      "error": "",
      "contact_name": "同名好友",
      "candidates": [
        {
          "id": "c1",
          "messages": [
            "这猫真会挑地方",
            "把你包当窝了"
          ]
        },
        {
          "id": "c2",
          "messages": [
            "后来咋拿回来的"
          ]
        },
        {
          "id": "c3",
          "messages": [
            "还赖着不走是吧"
          ]
        }
      ],
      "chosen_messages": [
        "后来咋拿回来的"
      ]
    }
  ],
  "feedback": [
    {
      "id": "m1",
      "peer": "wxid_a",
      "tag": "too_preachy",
      "scope": "peer",
      "created_at": 1795242684.5831108,
      "revision": 3,
      "rewrite": [
        "我都想原地睡了"
      ],
      "approved": true
    }
  ],
  "server_time": 1795242684.591905,
  "window_seconds": 3,
  "running": true
}
"""#
        let value = try JSONDecoder().decode(CicadaSnapshot.self, from: Data(payload.utf8))
        XCTAssertEqual(value.windowSeconds, 3)
        XCTAssertEqual(value.items.count, 2)
        let ready = try XCTUnwrap(value.items.first { $0.state == "ready" })
        let sent = try XCTUnwrap(value.items.first { $0.state == "sent" })
        XCTAssertEqual(ready.peer, "wxid_b")
        XCTAssertEqual(ready.candidates.first?.messages.count, 2)
        XCTAssertEqual(sent.peer, "wxid_a")
        XCTAssertEqual(sent.selectedID, "c2")
        XCTAssertEqual(sent.chosenMessages, ["后来咋拿回来的"])
        XCTAssertNil(sent.deadline)
        XCTAssertEqual(value.feedback.first?.scope, "peer")
        XCTAssertFalse(value.feedback.first?.rewrite.isEmpty ?? true)
        XCTAssertNil(value.feedback.first?.enabled, "Legacy services do not advertise toggle support.")
        XCTAssertNil(value.feedback.first?.sourceRevision)
        XCTAssertTrue(value.feedback.first?.isActiveExample ?? false, "Legacy approved references keep their previous meaning.")
        XCTAssertNil(value.snapshotRevision, "Older cloud snapshots remain wire compatible.")
    }

    func testExpressionMetadataAndOptimisticRequestFieldsUseExplicitWireNames() throws {
        let payload = #"{"id":"archived","peer":"p1","tag":"not_me","rewrite":["本人改稿"],"scope":"peer","approved":true,"created_at":90,"revision":4,"enabled":false,"contact_name":"模拟小夏","source_incoming":"猫把包当窝了","source_messages":["原来的回复"],"source_revision":3}"#
        let row = try JSONDecoder().decode(CicadaFeedback.self, from: Data(payload.utf8))
        XCTAssertEqual(row.enabled, false); XCTAssertFalse(row.isActiveExample)
        XCTAssertEqual(row.contactName, "模拟小夏")
        XCTAssertEqual(row.sourceIncoming, "猫把包当窝了")
        XCTAssertEqual(row.sourceMessages, ["原来的回复"])
        XCTAssertEqual(row.sourceRevision, 3)
        let legacy = CicadaFeedbackRequest(id: row.id, revision: 3, tag: row.tag, rewrite: row.rewrite, scope: row.scope, approved: true)
        let legacyBody = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(legacy)) as? [String: Any])
        XCTAssertNil(legacyBody["enabled"]); XCTAssertNil(legacyBody["feedback_revision"])
        let control = CicadaFeedbackRequest(id: row.id, revision: 3, tag: row.tag, rewrite: row.rewrite, scope: row.scope,
                                           approved: true, enabled: false, feedbackRevision: 4)
        let controlBody = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(control)) as? [String: Any])
        XCTAssertEqual(controlBody["enabled"] as? Bool, false)
        XCTAssertEqual(controlBody["feedback_revision"] as? Int, 4)
        XCTAssertNil(controlBody["feedbackRevision"])
    }
}

private actor NativeSnapshotFixture: CloudServing {
    nonisolated let baseURL = URL(fileURLWithPath: "/synthetic-native")
    private var value: CicadaSnapshot
    init(value: CicadaSnapshot) { self.value = value }
    func replace(_ value: CicadaSnapshot) { self.value = value }
    func cicadaSnapshot() async throws -> CicadaSnapshot { value }
    func status() async throws -> CloudStatus { throw CloudFailure.unavailable }
    func contacts() async throws -> CloudContacts { throw CloudFailure.unavailable }
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts { throw CloudFailure.unavailable }
    func prompt() async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func setRunning(_ enabled: Bool) async throws -> CloudStatus { throw CloudFailure.unavailable }
}
