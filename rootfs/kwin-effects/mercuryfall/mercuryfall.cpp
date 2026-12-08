/*
    Based on KWin's Fall Apart effect.
    SPDX-FileCopyrightText: 2007 Lubos Lunak <l.lunak@kde.org>
    SPDX-License-Identifier: GPL-2.0-or-later

    Pieces fall under gravity from where they were, tumbling a little and drifting sideways,
    stop on the bottom of the screen, rest there, and fade out over the last 40% of the animation.
*/
#include "effect/effecthandler.h"
#include "effect/effectwindow.h"
#include "effect/offscreeneffect.h"
#include <QHash>
#include <QRandomGenerator>
#include <cmath>

namespace KWin
{

struct Piece { qreal delay, drift, spin; };
struct FallAnimation
{
    EffectWindowDeletedRef deletedRef;
    std::chrono::milliseconds lastPresentTime = std::chrono::milliseconds::zero();
    qreal progress = 0;
    qreal floor = 0;            // bottom of the screen, in the window's own coordinates
    QList<Piece> pieces;
};

class MercuryFallEffect : public OffscreenEffect
{
    Q_OBJECT
public:
    static constexpr int Block = 40;
    static constexpr qreal FadeFrom = 0.6;
    MercuryFallEffect()
    {
        connect(effects, &EffectsHandler::windowClosed, this, &MercuryFallEffect::closed);
        connect(effects, &EffectsHandler::windowDataChanged, this, &MercuryFallEffect::dataChanged);
    }
    static bool supported() { return OffscreenEffect::supported() && effects->animationsSupported(); }
    bool isActive() const override { return !windows.isEmpty(); }
    int requestedEffectChainPosition() const override { return 70; }

    void prePaintScreen(ScreenPrePaintData &data, std::chrono::milliseconds presentTime) override
    {
        if (!windows.isEmpty()) data.mask |= PAINT_SCREEN_WITH_TRANSFORMED_WINDOWS;
        effects->prePaintScreen(data, presentTime);
    }
    void prePaintWindow(EffectWindow *w, WindowPrePaintData &data, std::chrono::milliseconds presentTime) override
    {
        auto it = windows.find(w);
        if (it != windows.end()) {
            const int dt = it->lastPresentTime.count() ? (presentTime - it->lastPresentTime).count() : 0;
            it->lastPresentTime = presentTime;
            it->progress = std::min<qreal>(1.0, it->progress + dt / animationTime(std::chrono::milliseconds(1500)));
            data.setTransformed();
        }
        effects->prePaintWindow(w, data, presentTime);
    }
    void postPaintScreen() override
    {
        for (auto it = windows.begin(); it != windows.end();) {
            if (it->progress < 1) { ++it; continue; }
            unredirect(it.key());
            it = windows.erase(it);
        }
        effects->addRepaintFull();
        effects->postPaintScreen();
    }

protected:
    void apply(EffectWindow *w, int, WindowPaintData &data, WindowQuadList &quads) override
    {
        auto it = windows.find(w);
        if (it == windows.end()) return;
        const qreal p = it->progress, h = std::max<qreal>(1, w->height());
        quads = quads.makeGrid(Block);
        // gravity: a piece that starts falling at time 0 covers the window's height plus the gap below it by p = 0.55
        const qreal fallSpan = std::max<qreal>(h, it->floor);
        const qreal g = fallSpan / (0.55 * 0.55);
        int i = 0;
        for (WindowQuad &quad : quads) {
            if (i >= it->pieces.size()) {
                // bottom rows go first, so the window crumbles from the bottom up
                const qreal cy = (quad[0].y() + quad[2].y()) / 2;
                auto *r = QRandomGenerator::global();
                it->pieces.append({0.18 * (1 - std::clamp(cy / h, 0.0, 1.0)) + r->bounded(0.06), (r->bounded(2.0) - 1) * 70, (r->bounded(2.0) - 1) * M_PI * 0.9});
            }
            const Piece &pc = it->pieces[i++];
            const qreal bottom = std::max(quad[2].y(), quad[3].y());
            const qreal s = std::max<qreal>(0, p - pc.delay);
            const qreal room = std::max<qreal>(0, it->floor - bottom);
            const qreal drop = std::min(room, 0.5 * g * s * s);
            const qreal landed = drop >= room ? std::sqrt(2 * room / g) : s;   // time it hit the floor: drift and spin stop there
            const qreal dx = pc.drift * landed, angle = pc.spin * landed;
            QPointF c((quad[0].x() + quad[2].x()) / 2 + dx, (quad[0].y() + quad[2].y()) / 2 + drop);
            for (int j = 0; j < 4; ++j) {
                const qreal x = quad[j].x() + dx - c.x(), y = quad[j].y() + drop - c.y();
                quad[j].move(c.x() + x * std::cos(angle) - y * std::sin(angle), c.y() + x * std::sin(angle) + y * std::cos(angle));
            }
            // a piece that tumbled can poke below the floor: lift it so it rests on the ground
            qreal low = 0;
            for (int j = 0; j < 4; ++j) low = std::max(low, quad[j].y() - it->floor);
            if (low > 0) for (int j = 0; j < 4; ++j) quad[j].move(quad[j].x(), quad[j].y() - low);
        }
        if (p > FadeFrom) data.multiplyOpacity(1 - (p - FadeFrom) / (1 - FadeFrom));
    }

private Q_SLOTS:
    void closed(EffectWindow *w)
    {
        if (effects->activeFullScreenEffect() || !real(w) || !w->isVisible()) return;
        const void *e = w->data(WindowClosedGrabRole).value<void *>();
        if (e && e != this) return;
        w->setData(WindowClosedGrabRole, QVariant::fromValue(static_cast<void *>(this)));
        FallAnimation &a = windows[w];
        a.deletedRef = EffectWindowDeletedRef(w);
        a.floor = effects->clientArea(ScreenArea, w).bottom() - w->y();
        redirect(w);
    }
    void dataChanged(EffectWindow *w, int role)
    {
        if (role != WindowClosedGrabRole || w->data(role).value<void *>() == this) return;
        auto it = windows.find(w);
        if (it != windows.end()) { unredirect(it.key()); windows.erase(it); }
    }

private:
    static bool real(EffectWindow *w)
    {
        return w->isNormalWindow() && !w->isPopupWindow() && !w->isOutline() && !w->isLockScreen() && !(w->isX11Client() && !w->isManaged());
    }
    QHash<EffectWindow *, FallAnimation> windows;
};

KWIN_EFFECT_FACTORY_SUPPORTED(MercuryFallEffect, "metadata.json", return MercuryFallEffect::supported();)

} // namespace KWin

#include "mercuryfall.moc"
