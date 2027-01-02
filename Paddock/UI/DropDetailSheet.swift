import SwiftUI
import SwiftData
import EventKit
import UIKit

/// A render-only preview. Only explicit attendance creates a personal copy.
private struct SlabDetailPreview: View {
    let event: DropEvent
    let close: () -> Void

    var body: some View {
        let master = StudioPrint(event: event, record: nil)
        let label = [AppLanguage.text("纪念卡预览"), event.displayTitle,
                     event.displayLocation, event.occurrenceText].joined(separator: "，")
        CardInspector(title: event.displayTitle, label: label, closeLabel: "返回", onClose: close) { light in
            StudioFace(print: master, light: light, inspecting: true)
        } reverse: { light in
            StudioReverse(edition: master, light: light)
        } actions: {
            Text("纪念卡预览").font(.caption).accessibilityIdentifier("preview-only")
        }
    }
}

struct BookingDateLabel: View {
    let event: DropEvent

    var body: some View {
        if let start = event.bookingStartTime {
            let format = Date.FormatStyle(date: .abbreviated, time: .shortened,
                                          locale: AppLanguage.selected.locale, timeZone: event.timeZone)
            Text(verbatim: start.formatted(format)).timingType()
        } else {
            Text("时间待公布")
        }
    }
}

/// Detail and itinerary have the same last-mile check. Leaving the screen or
/// switching apps cancels the handoff, even when the network reply arrives late.
struct BookingButton: View {
    let event: DropEvent
    let url: URL
    let check: @MainActor (DropEvent) async -> BookingCheck
    @Environment(\.openURL) private var openURL
    @Environment(\.scenePhase) private var phase
    @State private var pending: DropEvent?
    @State private var message: String?

    private var title: LocalizedStringKey {
        event.bookingStatus == "waitlist" ? "候补登记" : "前往预约"
    }

    var body: some View {
        Button {
            guard pending == nil, phase == .active else { return }
            #if MUSE_INTEGRATION && targetEnvironment(simulator)
            ArrivalClock.mark("BOOKING_TAP")
            #endif
            pending = event
        } label: {
            Group {
                if pending != nil {
                    ProgressView("正在核验预约入口")
                } else {
                    ViewThatFits(in: .horizontal) {
                        HStack {
                            Label(title, systemImage: "arrow.up.right.square")
                                .fontWeight(.semibold).fixedSize()
                            Spacer(minLength: 12)
                            Text(verbatim: url.host() ?? "").font(.caption).fixedSize()
                        }
                        VStack(spacing: 2) {
                            Label(title, systemImage: "arrow.up.right.square")
                                .fontWeight(.semibold)
                            Text(verbatim: url.host() ?? "").font(.caption)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 44)
            .contentShape(Rectangle())
        }
        .disabled(pending != nil)
        .accessibilityIdentifier("booking-link")
        #if MUSE_INTEGRATION
        .accessibilityValue(Text(verbatim: url.absoluteString))
        #endif
        .onChange(of: phase) { _, value in if value != .active { pending = nil } }
        .onDisappear { pending = nil }
        .task(id: pending) {
            guard let displayed = pending else { return }
            let result = await check(displayed)
            guard !Task.isCancelled, pending == displayed else { return }
            pending = nil
            guard phase == .active else { return }
            switch result {
            case .confirmed(let destination) where displayed.bookingURL == destination && url == destination:
                #if MUSE_INTEGRATION && targetEnvironment(simulator)
                ArrivalClock.mark("BOOKING_VERIFIED")
                #endif
                openURL(destination) { accepted in
                    #if MUSE_INTEGRATION && targetEnvironment(simulator)
                    ArrivalClock.mark(accepted ? "BOOKING_ACCEPTED" : "BOOKING_REJECTED")
                    #endif
                    if !accepted { message = "未能打开预约页面，请稍后再试。" }
                }
            case .changed:
                message = "活动信息已更新，请核对后再预约。"
            default:
                message = "暂时无法核验预约入口，请稍后再试。"
            }
        }
        .alert("预约渠道", isPresented: Binding(get: { message != nil }, set: { if !$0 { message = nil } })) {
            Button("好") { message = nil }
        } message: {
            Text(AppLanguage.text(message ?? ""))
        }
    }
}

struct DropDetailSheet: View {
    let event: DropEvent
    let garage: Garage
    let current: Bool
    let checkBooking: @MainActor (DropEvent) async -> BookingCheck
    let confirmVisit: @MainActor (DropEvent) async -> Bool
    let onClose: () -> Void
    @Environment(\.modelContext) private var context
    @Environment(\.dynamicTypeSize) private var type
    @State private var saving = false
    @State private var message: String?
    @State private var copied = false
    @State private var editingMemory = false
    @State private var previewingSlab = false
    @State private var collecting: DropEvent?
    @State private var souvenir: AttendanceRecord?
    @Namespace private var previewZoom
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var settingReminder = false

    private var accent: Color { Color(paddockHex: event.accentHex) }
    private var planned: Bool { garage.planned.contains(event.id) }
    private var mayPreview: Bool { current && event.canPreviewSlab }
    private var inCalendar: Bool { garage.calendarEntries.contains(event.id) }
    private var directBooking: URL? { current && !event.isSample ? event.bookingURL : nil }

    var body: some View {
        VStack(spacing: 0) {
            detailHeader.padding(.bottom, 10)
            detailBody.clipped()
            actionBar
        }
        .background { LiveryMist(accent: accent, companion: event.posterInk, immersive: true, showsMark: false) }
        .toolbar(.hidden, for: .navigationBar)
        .sheet(isPresented: $editingMemory) { MemoryEditor(event: event, garage: garage) }
        .task(id: collecting) {
            guard let requested = collecting else { return }
            await collect(requested)
        }
        .fullScreenCover(isPresented: Binding(get: { souvenir != nil }, set: { if !$0 { souvenir = nil } })) {
            if let record = souvenir, let original = record.cardEvent {
                KeepsakeInspector(event: original, record: record, onClose: { souvenir = nil },
                                  actionTitle: "完成", closeLabel: "返回") { souvenir = nil }
                    .modifier(PosterMotionScope())
                    #if MUSE_INTEGRATION && targetEnvironment(simulator)
                    .onAppear { ArrivalClock.mark("COLLECT_SHOWN") }
                    #endif
            }
        }
        .onChange(of: mayPreview) { _, available in
            if !available { previewingSlab = false }
        }
        .fullScreenCover(isPresented: $previewingSlab) {
            let preview = SlabDetailPreview(event: event) { previewingSlab = false }
                .modifier(PosterMotionScope())
            if reduceMotion { preview }
            else { preview.navigationTransition(.zoom(sourceID: event.id, in: previewZoom)) }
        }
        .alert("活动操作", isPresented: Binding(get: { message != nil }, set: { if !$0 { message = nil } })) {
            Button("好") { message = nil }
        } message: {
            Text(AppLanguage.text(message ?? ""))
        }
    }

    private var detailHeader: some View {
        VStack(alignment: .trailing, spacing: 2) {
            GlassEffectContainer(spacing: 8) {
                HStack {
                    Button(action: onClose) {
                        Image(systemName: "chevron.backward").font(.headline)
                            .frame(width: 46, height: 46)
                            .contentShape(.circle)
                    }
                    .glassEffect(.regular.interactive(), in: .circle)
                    .accessibilityLabel("返回").accessibilityIdentifier("close-detail")
                    Spacer()
                    Button { togglePlan() } label: {
                        Label(planned ? "移出行程" : "加入行程", systemImage: planned ? "calendar.badge.minus" : "calendar.badge.plus").font(.subheadline.weight(.semibold))
                            .padding(.horizontal, 12).frame(minHeight: 46)
                            .contentShape(.capsule)
                    }
                    .glassEffect(.regular.interactive(), in: .capsule)
                    .accessibilityLabel(planned ? "移出行程" : "加入行程")
                    .accessibilityIdentifier("toggle-plan")
                    .disabled(!current && !planned)
                }
                .buttonStyle(.plain)
                .padding(.horizontal, 20).padding(.vertical, 4)
            }
            if current {
                Text("加入行程仅用于个人安排，不代表已获得活动名额。").font(.caption).foregroundStyle(.secondary).padding(.horizontal, 20)
            } else {
                Label("已移出活动列表，仅显示上次保存的信息", systemImage: "archivebox")
                    .font(.subheadline.weight(.medium)).padding(.horizontal, 20)
                    .accessibilityIdentifier("saved-snapshot")
            }
        }
    }

    private var detailBody: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                CoverArt(event: event, feature: true, detail: true, allowPreview: mayPreview)
                if mayPreview {
                    Button { previewingSlab = true } label: {
                        HStack {
                            Label("纪念卡预览", systemImage: "rectangle.on.rectangle.angled")
                                .font(.subheadline.weight(.semibold))
                            Spacer()
                            Image(systemName: "arrow.up.left.and.arrow.down.right")
                                .font(.caption.weight(.medium))
                        }.frame(minHeight: 44).contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .matchedTransitionSource(id: event.id, in: previewZoom)
                    .accessibilityLabel("纪念卡预览")
                    .accessibilityHint("预览不会计入到场记录")
                    .accessibilityIdentifier("event-slab-preview")
                }
                VStack(alignment: .leading, spacing: 8) {
                    Text([event.team?.title, event.typeTitle].compactMap { $0 }.map(AppLanguage.text).joined(separator: "  /  ")).font(.subheadline.weight(.semibold))
                        .foregroundStyle(.secondary)
                    Text(event.displayTitle).font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    if !event.isSample {
                        Text(verbatim: event.occurrenceText).timingType().fontWeight(.medium)
                            .accessibilityLabel("举办时间，\(event.occurrenceText)")
                    }
                    Label(event.location.isEmpty ? AppLanguage.text("地点待公布") : event.displayLocation, systemImage: "mappin.and.ellipse")
                        .font(.subheadline).foregroundStyle(.secondary)
                }
                if !event.isSample {
                    VStack(alignment: .leading, spacing: 8) {
                        LabeledContent("状态", value: current ? event.statusText : AppLanguage.text("本地存档"))
                            .accessibilityElement(children: .ignore)
                            .accessibilityLabel("活动状态")
                            .accessibilityValue(current ? event.statusText : AppLanguage.text("本地存档"))
                            .accessibilityIdentifier("event-lifecycle")
                        if current { LabeledContent("预约状态", value: AppLanguage.text(event.bookingText)) }
                        if let venue = event.venue { LabeledContent("场地", value: venue) }
                        if let region = event.region { LabeledContent("地区", value: region) }
                        if let point = event.coordinates {
                            LabeledContent("坐标", value: String(format: "%.5f, %.5f", point.latitude, point.longitude)).timingType()
                        }
                        if let pricing = event.pricing {
                            let amounts = [pricing.amount_min, pricing.amount_max].compactMap { $0?.formatted() }
                            let price = pricing.display_label ?? ([amounts.joined(separator: " – "), pricing.currency ?? ""].filter { !$0.isEmpty }.joined(separator: " "))
                            if !price.isEmpty { LabeledContent("价格", value: price).timingType() }
                        }
                        LabeledContent("主办方", value: event.organizer ?? AppLanguage.text("待公布"))
                        LabeledContent("当地时区", value: event.timeZoneID.isEmpty ? AppLanguage.text("待公布") : event.timeZoneID)
                        LabeledContent("信息核验", value: AppLanguage.text(event.verifiedAt == nil ? "尚无核验记录" : "已有核验记录"))
                        if let drivers = event.drivers, !drivers.isEmpty { LabeledContent("出席车手", value: drivers.joined(separator: " · ")) }
                        if inCalendar {
                            Text("系统日历保存的是写入时的活动信息。时间或状态有变时，请核对已保存的日程。")
                                .font(.footnote).foregroundStyle(.secondary)
                        }
                    }
                }
                if current && event.scheduled && !event.hasFinished(at: .now) && (event.upcomingBookingTime != nil || event.isSample) { CountdownPanel(event: event, accent: accent) }
                Button {
                    var ids = garage.collectedPosters ?? []
                    if ids.contains(event.id) { ids.removeAll { $0 == event.id } }
                    else { ids.append(event.id) }
                    garage.collectedPosters = ids
                    do { try context.save() }
                    catch {
                        context.rollback()
                        message = AppLanguage.format("海报保存失败：%@", error.localizedDescription)
                    }
                } label: {
                    Label(garage.collectedPosters?.contains(event.id) == true ? "取消收藏" : "收藏活动",
                          systemImage: "square.stack.3d.up").frame(minHeight: 44)
                }
                .buttonStyle(.glass)
                .accessibilityIdentifier("toggle-poster")
                if current && !attended && event.canCollectNow(at: .now) {
                    Button {
                        #if MUSE_INTEGRATION && targetEnvironment(simulator)
                        ArrivalClock.mark("COLLECT_TAP")
                        #endif
                        collecting = event
                    } label: {
                        Label(collecting == nil ? "我已到场，领取纪念卡" : "正在核对活动",
                              systemImage: "rectangle.on.rectangle.angled").frame(minHeight: 44)
                    }
                    .buttonStyle(.glassProminent)
                    .disabled(collecting != nil)
                    .accessibilityIdentifier("collect-now")
                    Text("按举办地时间记录本次到场，仅保存在本机。")
                        .font(.caption).foregroundStyle(.secondary)
                } else if event.isSample || attended || (current && event.canRecordAttendance(at: .now)) {
                    Button {
                        editingMemory = true
                    } label: {
                        Label(attended ? "编辑到场记录" : "记录我已到场", systemImage: attended ? "checkmark.circle.fill" : "checkmark.circle")
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("toggle-attendance")
                    .disabled(collecting != nil)
                }
                if !event.isSample {
                    if current && (reminding || event.reminderTime(now: .now) != nil) {
                        Button {
                            settingReminder = true
                            Task { await changeReminder() }
                        } label: {
                            Label(reminding ? "取消本地提醒" : "提醒我", systemImage: reminding ? "bell.fill" : "bell")
                                .frame(minHeight: 44)
                        }.disabled(settingReminder).accessibilityIdentifier("toggle-reminder")
                        if let time = event.reminderTime(now: .now) {
                            Text("提醒时刻 · \(event.timestamp(time))").font(.caption).timingType()
                        }
                    }
                }
                VStack(alignment: .leading, spacing: 10) {
                    Text("活动情报").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                    Text(event.summary.isEmpty ? AppLanguage.text("活动说明待公布") : event.displaySummary).font(.body).lineSpacing(4)
                }
                Divider()
                VStack(alignment: .leading, spacing: 7) {
                    Text("预约渠道").font(.headline)
                    if event.isSample {
                        Text(event.displayBookingChannel)
                        Text("内置示例活动 · 时间与预约信息仅供体验").font(.caption).foregroundStyle(.secondary)
                    } else {
                        if current && event.acceptsEntry && !event.bookingChannel.isEmpty && DropEvent.webURL(event.bookingChannel) == nil { Text(event.displayBookingChannel) }
                        if let url = directBooking {
                            Text(verbatim: url.host() ?? "").foregroundStyle(.secondary)
                        } else {
                            Text("暂无可用预约入口").foregroundStyle(.secondary)
                        }
                        Divider()
                        Text("信息来源").font(.headline)
                        ForEach(Array(event.sources.enumerated()), id: \.offset) { _, source in
                            Link(destination: source.sourceURL) {
                                Label(source.sourceURL.host() ?? source.sourceID, systemImage: "arrow.up.right.square")
                                    .frame(minHeight: 44)
                            }
                        }
                        if let verified = event.lastObservedAt {
                            Text("最近来源记录 · \(event.timestamp(verified))").font(.caption).timingType()
                        }
                        if let verifiedAt = event.verifiedAt { Text("最近核验 · \(event.timestamp(verifiedAt))").font(.caption).timingType() }
                        if let url = event.announcementURL { Link("官方公告", destination: url) }
                    }
                }
            }
            .frame(maxWidth: 620, alignment: .leading)
            .frame(maxWidth: .infinity)
            .padding(.horizontal, 22).padding(.vertical, 14)
        }
    }

    private var actionBar: some View {
        let ticket = directBooking
        let compactCalendar = ticket != nil && !type.isAccessibilitySize
        return GlassEffectContainer(spacing: 8) {
            let layout = type.isAccessibilitySize ? AnyLayout(VStackLayout(spacing: 10)) : AnyLayout(HStackLayout(spacing: 10))
            layout {
                if event.isSample { Button {
                    UIPasteboard.general.string = event.displayBookingChannel
                    copied = true
                } label: {
                    Label(copied ? "已复制" : "复制预约信息", systemImage: copied ? "checkmark" : "doc.on.doc")
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .glassEffect(.regular.interactive(), in: .capsule)
                } } else if let ticket {
                    BookingButton(event: event, url: ticket, check: checkBooking)
                        .buttonStyle(.glassProminent)
                        .layoutPriority(1)
                }
                Button {
                    guard !saving, !inCalendar else { return }
                    saving = true
                    Task { await addToCalendar() }
                } label: {
                    let calendar = Label(inCalendar ? "已写入日历" : (saving ? "写入中" : "写入日历"),
                                         systemImage: inCalendar ? "checkmark" : "calendar.badge.plus")
                    if compactCalendar {
                        calendar.labelStyle(.iconOnly)
                            .frame(width: 48, height: 48)
                            .glassEffect(.regular.interactive(), in: .circle)
                    } else {
                        calendar.frame(maxWidth: .infinity, minHeight: 48)
                            .glassEffect(.regular.tint(accent.opacity(0.35)).interactive(), in: .capsule)
                    }
                }
                .disabled(!current || saving || inCalendar || event.occurrence == nil)
            }
            .font(.subheadline.weight(.semibold))
            .buttonStyle(.plain)
            .frame(maxWidth: 620)
            .padding(.horizontal, 16).padding(.vertical, 6)
        }
    }

    private func togglePlan() {
        if planned {
            garage.planned.removeAll { $0 == event.id }
            garage.planBaselines[event.id] = nil
        } else {
            garage.planned.append(event.id)
            garage.planBaselines[event.id] = PlanBaseline(event)
        }
        do { try context.save() }
        catch {
            context.rollback()
            message = AppLanguage.format("行程保存失败：%@", error.localizedDescription)
        }
    }

    private var attended: Bool { garage.attendance?.contains { $0.eventID == event.id } == true }

    @MainActor
    private func collect(_ requested: DropEvent) async {
        defer { collecting = nil }
        let retry = "暂时无法确认活动仍在进行，请刷新后重试。"
        guard await confirmVisit(requested), !Task.isCancelled else {
            if !Task.isCancelled { message = AppLanguage.text(retry) }
            return
        }
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        ArrivalClock.mark("COLLECT_VERIFIED")
        #endif
        do {
            guard let record = try garage.collectNow(requested, at: .now, encodePrint: { record in
                try JSONEncoder().encode(StudioPrint(event: requested, record: record))
            }) else { message = AppLanguage.text(retry); return }
            try context.save()
            #if MUSE_INTEGRATION && targetEnvironment(simulator)
            ArrivalClock.mark("COLLECT_SAVED")
            #endif
            souvenir = record
        } catch {
            context.rollback()
            message = error.localizedDescription
        }
    }
    private var reminding: Bool { garage.reminderIDs?.contains(event.id) == true }

    @MainActor
    private func changeReminder() async {
        defer { settingReminder = false }
        do {
            if reminding {
                garage.reminderIDs?.removeAll { $0 == event.id }
                try context.save()
                LocalEventReminder.remove(event.id, garage: garage)
            } else {
                try await LocalEventReminder.schedule(event, garage: garage, askPermission: true)
                var ids = garage.reminderIDs ?? []
                if !ids.contains(event.id) { ids.append(event.id) }
                garage.reminderIDs = ids
                do { try context.save() }
                catch { LocalEventReminder.remove(event.id, garage: garage); throw error }
            }
        } catch {
            context.rollback()
            message = error.localizedDescription
        }
    }

    @MainActor
    private func addToCalendar() async {
        defer { saving = false }
        guard current, let occurrence = event.occurrence, !inCalendar else { return }
        do {
            try await occurrence.write(title: event.isSample ? AppLanguage.format("【围场示例】%@ · 开放预约", event.displayTitle) : event.displayTitle,
                                       location: event.location.isEmpty ? nil : event.displayLocation,
                                       notes: event.isSample ? event.displayBookingChannel : event.sources.first?.sourceURL.absoluteString)
        } catch { message = error.localizedDescription; return }
        garage.calendarEntries.append(event.id)
        do { try context.save() }
        catch { message = "已写入系统日历，本地写入记录暂时无法保存。" }
    }
}

private struct CountdownPanel: View {
    let event: DropEvent
    let accent: Color

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("预约开放").font(.headline)
            if let start = event.bookingStartTime {
                TimelineView(.periodic(from: .now, by: 1)) { tick in
                    VStack(alignment: .leading, spacing: 10) {
                        if tick.date < start {
                            Text(verbatim: DropClock(until: start, from: tick.date).digits)
                                .font(.largeTitle.bold()).timingType()
                                .minimumScaleFactor(0.7).lineLimit(1)
                        } else {
                            Text(event.isSample ? AppLanguage.text("已开放") : AppLanguage.text(event.bookingText)).font(.title.bold())
                        }
                        if let progress = event.progress(at: tick.date) {
                            ProgressView(value: progress).tint(accent)
                                .accessibilityLabel("距放号时间进度")
                        }
                    }
                }
                VStack(alignment: .leading, spacing: 3) {
                    BookingDateLabel(event: event).timingType()
                    Text(event.timeZone.identifier).fontDesign(.monospaced)
                }
                .font(.caption).foregroundStyle(.secondary)
            } else {
                Text("时间待公布").font(.title2.bold())
                Text("可以先将活动加入行程。")
                    .font(.subheadline).foregroundStyle(.secondary)
            }
        }
    }
}
