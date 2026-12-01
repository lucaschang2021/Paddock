import SwiftUI
import SwiftData
import EventKit
import UIKit

struct BookingDateLabel: View {
    let event: DropEvent

    var body: some View {
        if let start = event.bookingStartTime {
            let format = Date.FormatStyle(date: .abbreviated, time: .shortened,
                                          locale: Locale(identifier: "zh_CN"), timeZone: event.timeZone)
            Text(verbatim: start.formatted(format)).timingType()
        } else {
            Text("时间待公布")
        }
    }
}

struct DropDetailSheet: View {
    let event: DropEvent
    let garage: Garage
    let onClose: () -> Void
    @Environment(\.modelContext) private var context
    @Environment(\.dynamicTypeSize) private var type
    @State private var saving = false
    @State private var message: String?
    @State private var copied = false

    private var accent: Color { Color(paddockHex: event.accentHex) }
    private var planned: Bool { garage.planned.contains(event.id) }
    private var inCalendar: Bool { garage.calendarEntries.contains(event.id) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                HolographicPoster(event: event, interactive: true)
                VStack(alignment: .leading, spacing: 8) {
                    Text("\(event.team.title)  /  \(event.category.title)").font(.subheadline.weight(.semibold))
                        .foregroundStyle(.secondary)
                    Text(event.title).font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    Label(event.location, systemImage: "mappin.and.ellipse")
                        .font(.subheadline).foregroundStyle(.secondary)
                }
                CountdownPanel(event: event, accent: accent)
                Button {
                    var ids = garage.collectedPosters ?? []
                    if ids.contains(event.id) { ids.removeAll { $0 == event.id } }
                    else { ids.append(event.id) }
                    garage.collectedPosters = ids
                    do { try context.save() }
                    catch {
                        context.rollback()
                        message = "海报保存失败：\(error.localizedDescription)"
                    }
                } label: {
                    Label(garage.collectedPosters?.contains(event.id) == true ? "移出收藏墙" : "收藏海报",
                          systemImage: "square.stack.3d.up").frame(minHeight: 44)
                }
                .buttonStyle(.glass)
                .accessibilityIdentifier("toggle-poster")
                VStack(alignment: .leading, spacing: 10) {
                    Text("活动情报").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                    Text(event.summary).font(.body).lineSpacing(4)
                }
                Divider()
                VStack(alignment: .leading, spacing: 7) {
                    Text("预约渠道").font(.headline)
                    Text(event.bookingChannel)
                    Text("内置示例活动 · 时间与预约信息仅供体验")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: 620, alignment: .leading)
            .frame(maxWidth: .infinity)
            .padding(.horizontal, 22).padding(.vertical, 14)
        }
        .safeAreaInset(edge: .top, spacing: 0) {
            GlassEffectContainer(spacing: 8) {
                HStack {
                    Spacer()
                    Button(action: onClose) {
                        Image(systemName: "chevron.backward").font(.headline)
                            .frame(width: 46, height: 46)
                            .contentShape(.circle)
                    }
                    .glassEffect(.regular.interactive(), in: .circle)
                    .accessibilityLabel("返回").accessibilityIdentifier("close-detail")
                    Button { togglePlan() } label: {
                        Image(systemName: planned ? "bookmark.fill" : "bookmark").font(.headline)
                            .frame(width: 46, height: 46)
                            .contentShape(.circle)
                    }
                    .glassEffect(.regular.interactive(), in: .circle)
                    .accessibilityLabel(planned ? "移出行程" : "加入行程")
                    .accessibilityIdentifier("toggle-plan")
                }
                .buttonStyle(.plain)
                .padding(.horizontal, 20).padding(.vertical, 4)
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) { actionBar }
        .background { LiveryMist(accent: accent, companion: event.posterInk, immersive: true) }
        .toolbar(.hidden, for: .navigationBar)
        .alert("活动操作", isPresented: Binding(get: { message != nil }, set: { if !$0 { message = nil } })) {
            Button("好") { message = nil }
        } message: {
            Text(message ?? "")
        }
    }

    private var actionBar: some View {
        GlassEffectContainer(spacing: 8) {
            let layout = type.isAccessibilitySize ? AnyLayout(VStackLayout(spacing: 10)) : AnyLayout(HStackLayout(spacing: 10))
            layout {
                Button {
                    UIPasteboard.general.string = event.bookingChannel
                    copied = true
                } label: {
                    Label(copied ? "已复制" : "复制预约信息", systemImage: copied ? "checkmark" : "doc.on.doc")
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .glassEffect(.regular.interactive(), in: .capsule)
                }
                Button {
                    guard !saving, !inCalendar else { return }
                    saving = true
                    Task { await addToCalendar() }
                } label: {
                    Label(inCalendar ? "已写入日历" : (saving ? "写入中" : "写入日历"),
                          systemImage: inCalendar ? "checkmark" : "calendar.badge.plus")
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .glassEffect(.regular.tint(accent.opacity(0.35)).interactive(), in: .capsule)
                }
                .disabled(saving || inCalendar || event.bookingStartTime == nil)
            }
            .font(.subheadline.weight(.semibold))
            .buttonStyle(.plain)
            .frame(maxWidth: 620)
            .padding(.horizontal, 16).padding(.vertical, 6)
        }
    }

    private func togglePlan() {
        if planned { garage.planned.removeAll { $0 == event.id } }
        else { garage.planned.append(event.id) }
        do { try context.save() }
        catch {
            context.rollback()
            message = "行程保存失败：\(error.localizedDescription)"
        }
    }

    @MainActor
    private func addToCalendar() async {
        defer { saving = false }
        guard let start = event.bookingStartTime, !inCalendar else { return }
        let store = EKEventStore()
        do {
            guard try await store.requestWriteOnlyAccessToEvents() else {
                message = "请在系统设置中允许「围场」添加日历事件。"
                return
            }
            guard let calendar = store.defaultCalendarForNewEvents else {
                message = "系统中没有可写入的默认日历。"
                return
            }
            let entry = EKEvent(eventStore: store)
            entry.calendar = calendar
            entry.title = "【围场示例】\(event.title) · 开放预约"
            entry.startDate = start
            entry.endDate = start.addingTimeInterval(15 * 60)
            entry.timeZone = event.timeZone
            entry.location = event.location
            entry.notes = event.bookingChannel
            try store.save(entry, span: .thisEvent)
        } catch {
            message = "日历写入失败：\(error.localizedDescription)"
            return
        }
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
                            Text("已开放").font(.title.bold())
                        }
                        if let progress = event.progress(at: tick.date) {
                            ProgressView(value: progress).tint(accent)
                                .accessibilityLabel("距放号时间进度")
                        }
                    }
                }
                VStack(alignment: .leading, spacing: 3) {
                    BookingDateLabel(event: event).timingType()
                    Text(event.timeZoneID).fontDesign(.monospaced)
                }
                .font(.caption).foregroundStyle(.secondary)
            } else {
                Text("时间待公布").font(.title2.bold())
                Text("可以先加入行程，留存预约渠道。")
                    .font(.subheadline).foregroundStyle(.secondary)
            }
        }
    }
}
