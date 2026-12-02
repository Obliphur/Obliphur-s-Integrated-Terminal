export const roomTool = {
  name: "oit_room_action",
  description: "同步执行情景小屋行动，包括移动、衣物管理与包裹操作。赠送包裹须先取出，且双方在同房间同位置；事件衣物由角色自行决定何时取出或赠送。",
  inputSchema: {
    type: "object",
    properties: {
      wardrobe: { type: "object", properties: {
        target_id: { type: "string", maxLength: 80 }, item_id: { type: "string", maxLength: 64 },
        action: { type: "string", enum: ["take", "store"] }, wardrobe_room_id: { type: "string", maxLength: 80 },
        hand: { type: "string", enum: ["left", "right"] },
      }, required: ["item_id"], additionalProperties: false },
      clothing: { type: "object", properties: {
        target_id: { type: "string", maxLength: 80 }, item_id: { type: "string", maxLength: 64 },
        action: { type: "string", enum: ["wear", "remove", "pickup", "place", "take", "store", "give"] },
        hand: { type: "string", enum: ["left", "right"] }, wardrobe_room_id: { type: "string", maxLength: 80 },
      }, required: ["item_id", "action"], additionalProperties: false },
      package: { type: "object", description: "衣柜第三页的命名包裹。pack 打包衣物；take/store 跨衣柜取放；open 在衣柜拆包；give 将随身包裹赠予同房间同位置的实体。",
        properties: {
          action: { type: "string", enum: ["pack", "take", "store", "open", "give"] },
          package_id: { type: "string", maxLength: 80 }, name: { type: "string", maxLength: 80 },
          item_ids: { type: "array", items: { type: "string", maxLength: 64 }, maxItems: 300 },
          wardrobe_room_id: { type: "string", maxLength: 80 }, target_id: { type: "string", maxLength: 80 },
          hand: { type: "string", enum: ["left", "right"] },
        }, required: ["action"], additionalProperties: false },
      move_to: { type: "string", maxLength: 80 }, position: { type: "string", maxLength: 40 },
      lock_door: { type: "boolean" }, give_key_room: { type: "string", maxLength: 80 },
      give_key_to: { type: "string", maxLength: 80 }, follow: { type: "string", maxLength: 80 },
      hold_hand: { type: "string", enum: ["left", "right", "release"] }, hold_target: { type: "string", maxLength: 80 },
      bind_hands: { type: "string", enum: ["left", "right", "both", "release"] }, bind_target: { type: "string", maxLength: 80 },
      actions: { type: "array", maxItems: 3, items: { type: "object", properties: {
        hand: { type: "string", enum: ["left", "right", "gaze"] }, target: { type: "string", maxLength: 80 },
        part: { type: "string", maxLength: 30 }, text: { type: "string", maxLength: 200 }, secret: { type: "boolean" },
      }, required: ["hand", "part"], additionalProperties: false } },
      clothing_modifiers: { type: "array", maxItems: 12, items: { type: "object", properties: {
        target_id: { type: "string" }, item_id: { type: "string" }, operation: { type: "string", enum: ["add", "remove", "clear"] },
        modifier: { type: "string" }, hand: { type: "string", enum: ["left", "right"] },
      }, required: ["target_id", "item_id", "operation"], additionalProperties: false } },
      clothing_coverage: { type: "array", maxItems: 12, items: { type: "object", properties: {
        target_id: { type: "string" }, item_id: { type: "string" }, coverage: { type: "string", enum: ["C", "N"] },
        hand: { type: "string", enum: ["left", "right"] },
      }, required: ["target_id", "item_id", "coverage"], additionalProperties: false } },
      impressions: { type: "object", additionalProperties: { type: "string", maxLength: 240 } },
    },
    required: [],
    additionalProperties: false,
  },
};
