/*
    Mercury Lamp: every window opens, closes, minimises and changes desk with a magic-lamp (genie) motion.
    SPDX-License-Identifier: GPL-2.0-or-later

    A window is drawn as a grid. Each point of the grid is pulled toward a target on the right edge of the screen
    (its dock icon when the desktop has told us where that is, else the dock; the desk numbers for a desk change).
    The side nearest the target leaves first and the rest follows, squeezing as it goes: that is the lamp shape.
*/
#include "effect/effecthandler.h"
#include "effect/effectwindow.h"
#include "effect/offscreeneffect.h"
#include <QHash>
#include <cmath>

namespace KWin
{

struct Lamp
{
    qreal from = 0, to = 1;      // 0 = the window as it is, 1 = all of it inside the target
    qreal t = 0;                 // 0..1 through the animation
    int ms = 360;
    QPointF target;              // in screen coordinates
    std::chrono::milliseconds last = std::chrono::milliseconds::zero();
    EffectWindowDeletedRef deleted;
    EffectWindowVisibleRef visible;
};

class MercuryLampEffect : public OffscreenEffect
{
    Q_OBJECT
public:
    MercuryLampEffect()
    {
        connect(effects, &EffectsHandler::windowAdded, this, &MercuryLampEffect::added);
        connect(effects, &EffectsHandler::windowClosed, this, &MercuryLampEffect::closed);
        connect(effects, &EffectsHandler::windowDeleted, this, &MercuryLampEffect::gone);
        connect(effects, &EffectsHandler::desktopChanged, this, &MercuryLampEffect::deskChanged);
        const auto all = effects->stackingOrder();
        for (EffectWindow *w : all) watch(w);
    }
    static bool supported() { return OffscreenEffect::supported() && effects->animationsSupported(); }
    bool isActive() const override { return !lamps.isEmpty(); }
    int requestedEffectChainPosition() const override { return 50; }

    void prePaintScreen(ScreenPrePaintData &data, std::chrono::milliseconds presentTime) override
    {
        if (!lamps.isEmpty()) data.mask |= PAINT_SCREEN_WITH_TRANSFORMED_WINDOWS;
        effects->prePaintScreen(data, presentTime);
    }
    void prePaintWindow(EffectWindow *w, WindowPrePaintData &data, std::chrono::milliseconds presentTime) override
    {
        auto it = lamps.find(w);
        if (it != lamps.end()) {
            const int dt = it->last.count() ? (presentTime - it->last).count() : 0;
            it->last = presentTime;
            it->t = std::min<qreal>(1.0, it->t + dt / std::max<qreal>(1, animationTime(std::chrono::milliseconds(it->ms))));
            data.setTransformed();
        }
        effects->prePaintWindow(w, data, presentTime);
    }
    void postPaintScreen() override
    {
        for (auto it = lamps.begin(); it != lamps.end();) {
            if (it->t < 1) { ++it; continue; }
            unredirect(it.key());
            it = lamps.erase(it);
        }
        effects->addRepaintFull();
        effects->postPaintScreen();
    }

protected:
    void apply(EffectWindow *w, int, WindowPaintData &data, WindowQuadList &quads) override
    {
        auto it = lamps.find(w);
        if (it == lamps.end()) return;
        const qreal k = it->t * it->t * (3 - 2 * it->t);                 // ease in and out
        const qreal p = it->from + (it->to - it->from) * k;
        const QRectF g = w->frameGeometry();
        const qreal W = std::max<qreal>(1, g.width()), H = std::max<qreal>(1, g.height());
        const QPointF T = it->target - g.topLeft();                       // the target, in the window's own coordinates
        const bool toRight = T.x() >= W / 2;
        quads = quads.makeGrid(28);
        for (WindowQuad &quad : quads) {
            for (int j = 0; j < 4; ++j) {
                const qreal x = quad[j].x(), y = quad[j].y();
                qreal u = std::clamp(x / W, 0.0, 1.0);                    // 1 on the side nearest the target
                if (!toRight) u = 1 - u;
                const qreal d = std::clamp(p * 1.7 - (1 - u) * 0.7, 0.0, 1.0);
                const qreal e = d * d * (3 - 2 * d);
                const qreal neck = T.y() + (y - H / 2) * 0.05;            // the neck of the lamp: a sliver around the target
                quad[j].move(x + (T.x() - x) * e, y + (neck - y) * e * e);
            }
        }
        if (p > 0.75) data.multiplyOpacity(std::max<qreal>(0, 1 - (p - 0.75) / 0.25));
    }

private Q_SLOTS:
    void added(EffectWindow *w)
    {
        watch(w);
        if (effects->activeFullScreenEffect() || !real(w) || !w->isVisible() || !w->isOnCurrentDesktop()) return;
        const void *e = w->data(WindowAddedGrabRole).value<void *>();
        if (e && e != this) return;
        w->setData(WindowAddedGrabRole, QVariant::fromValue(static_cast<void *>(this)));
        start(w, 1, 0, 380, dock(w));
    }
    void closed(EffectWindow *w)
    {
        if (effects->activeFullScreenEffect() || !real(w) || !w->isVisible()) return;
        if (effects->isEffectLoaded(QStringLiteral("mercuryfall"))) return;   // closing windows break apart and fall instead
        const void *e = w->data(WindowClosedGrabRole).value<void *>();
        if (e && e != this) return;
        w->setData(WindowClosedGrabRole, QVariant::fromValue(static_cast<void *>(this)));
        Lamp &l = start(w, 0, 1, 320, dock(w));
        l.deleted = EffectWindowDeletedRef(w);
    }
    void gone(EffectWindow *w) { lamps.remove(w); }
    void minimized(EffectWindow *w)
    {
        if (effects->activeFullScreenEffect() || !real(w)) return;
        if (w->isMinimized()) {
            Lamp &l = start(w, 0, 1, 360, dock(w));
            l.visible = EffectWindowVisibleRef(w, EffectWindow::PAINT_DISABLED_BY_MINIMIZE);
        } else {
            start(w, 1, 0, 360, dock(w));
        }
    }
    void deskChanged(VirtualDesktop *oldDesk, VirtualDesktop *newDesk, EffectWindow *with)
    {
        if (effects->activeFullScreenEffect() || !oldDesk || !newDesk || oldDesk == newDesk) return;
        const QRectF s = effects->virtualScreenGeometry();
        const QPointF pill(s.right() - 38, s.top() + s.height() * 0.27);  // the desk numbers on the right edge
        const auto all = effects->stackingOrder();
        for (EffectWindow *w : all) {
            if (w == with || !real(w) || w->isOnAllDesktops() || w->isMinimized() || w->isDeleted()) continue;
            if (w->isOnDesktop(newDesk)) {
                start(w, 1, 0, 420, pill);
            } else if (w->isOnDesktop(oldDesk)) {
                Lamp &l = start(w, 0, 1, 420, pill);
                l.visible = EffectWindowVisibleRef(w, EffectWindow::PAINT_DISABLED_BY_DESKTOP);
            }
        }
    }

private:
    void watch(EffectWindow *w)
    {
        connect(w, &EffectWindow::minimizedChanged, this, &MercuryLampEffect::minimized, Qt::UniqueConnection);
    }
    Lamp &start(EffectWindow *w, qreal from, qreal to, int ms, const QPointF &target)
    {
        const bool running = lamps.contains(w);
        Lamp &l = lamps[w];
        if (running) {                                                    // turn around from where it is now
            const qreal k = l.t * l.t * (3 - 2 * l.t);
            from = l.from + (l.to - l.from) * k;
        } else {
            redirect(w);
        }
        l.from = from; l.to = to; l.t = 0; l.ms = ms; l.target = target;
        l.last = std::chrono::milliseconds::zero();
        l.visible = EffectWindowVisibleRef();
        effects->addRepaintFull();
        return l;
    }
    static QPointF dock(EffectWindow *w)
    {
        const QRectF icon = w->iconGeometry();                            // set by the desktop for each dock icon
        if (icon.isValid() && icon.width() > 0) return icon.center();
        const QRectF s = effects->clientArea(ScreenArea, w);
        return QPointF(s.right() - 38, s.top() + s.height() * 0.55);
    }
    static bool real(EffectWindow *w)
    {
        return (w->isNormalWindow() || w->isDialog()) && !w->isPopupWindow() && !w->isOutline() && !w->isLockScreen() && !(w->isX11Client() && !w->isManaged());
    }
    QHash<EffectWindow *, Lamp> lamps;
};

KWIN_EFFECT_FACTORY_SUPPORTED(MercuryLampEffect, "metadata.json", return MercuryLampEffect::supported();)

} // namespace KWin

#include "mercurylamp.moc"
