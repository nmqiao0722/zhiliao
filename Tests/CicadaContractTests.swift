// Generated from the isolated Python Controller's actual snapshot fixture.
import XCTest
@testable import ZhiliaoMobile

final class CicadaContractTests: XCTestCase {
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
    }
}
