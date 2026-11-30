import Foundation

struct MockFlowTracerClient: FlowTracerClient {
    let anchor: Date

    func events() async throws -> [DropEvent] {
        let announced = anchor.addingTimeInterval(-6 * 3_600)
        return [
            DropEvent(
                id: UUID(uuidString: "764E2901-D46A-4B48-95D2-7E8B2DB10001")!,
                title: "梅赛德斯-AMG 上海站快闪", team: .mercedes, category: .popup,
                location: "上海 · 静安大悦城南座 3F",
                bookingStartTime: anchor.addingTimeInterval(2 * 3_600 + 18 * 60),
                bookingChannel: "微信小程序：静安大悦城",
                posterURL: "asset://silver-arrows", accentHex: "00D2BE",
                summary: "银箭展车驶入静安。车迷可分时段入场，近距离观看碳纤维车身和比赛服，再到维修区主题印章台领取上海站纪念章。每个预约名额限一人。",
                coverTitle: "Silver\nArrows", edition: "SHANGHAI", timeZoneID: "Asia/Shanghai", announcedAt: announced
            ),
            DropEvent(
                id: UUID(uuidString: "764E2901-D46A-4B48-95D2-7E8B2DB10002")!,
                title: "adidas × Mercedes-AMG 围场系列", team: .mercedes, category: .merchDrop,
                location: "线上 · adidas 中国官方商城",
                bookingStartTime: anchor.addingTimeInterval(19 * 3_600),
                bookingChannel: "微信小程序：adidas 官方商城",
                posterURL: "asset://team-kit", accentHex: "A8CFC8",
                summary: "这次发售聚焦车队旅行系列。黑色防风夹克以银色三条纹和青色滚边收尾。开售时选择尺码，线上订单支持快递配送。",
                coverTitle: "Team\nIssue", edition: "TEAMWEAR", timeZoneID: "Asia/Shanghai", announcedAt: announced
            ),
            DropEvent(
                id: UUID(uuidString: "764E2901-D46A-4B48-95D2-7E8B2DB10003")!,
                title: "外滩 Pit Stop 咖啡快闪", team: .mclaren, category: .popup,
                location: "上海 · 外滩源",
                bookingStartTime: nil, bookingChannel: "微信小程序：外滩源",
                posterURL: "asset://pit-coffee", accentHex: "CC7047",
                summary: "从清晨的第一杯浓缩开始，在外滩交换车迷贴纸。现场供应限定拼配和木瓜橙杯套，分时预约的开放时间待公布。",
                coverTitle: "Pit Stop\nCafé", edition: "THE BUND", timeZoneID: "Asia/Shanghai", announcedAt: announced
            ),
            DropEvent(
                id: UUID(uuidString: "764E2901-D46A-4B48-95D2-7E8B2DB10004")!,
                title: "蒙扎 · Tifosi 观赛之夜", team: .ferrari, category: .watchParty,
                location: "意大利 · 蒙扎市中心",
                bookingStartTime: anchor.addingTimeInterval(2 * 86_400),
                bookingChannel: "预约渠道：Monza Fan Village 官网",
                posterURL: "asset://monza", accentHex: "DC0000",
                summary: "意大利车迷广场将开放露天大屏，转播正赛并举办赛后讨论。意文活动说明已整理为中文，预约时间按蒙扎当地时区显示。",
                coverTitle: "Rosso\nCorsa", edition: "MONZA", timeZoneID: "Europe/Rome", announcedAt: announced
            )
        ]
    }
}
