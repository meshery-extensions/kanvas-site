// Register Plugin
gsap.registerPlugin(ScrollTrigger);

// 1. Header Timeline
let tl = gsap.timeline({
    defaults: { ease: "power4.out" }
});

const navLinks = document.querySelectorAll(".main-nav ul li a");
if (navLinks.length > 0) {
    tl.from(navLinks, { opacity: 0, y: -50, duration: 1, stagger: 0.2 });
}
if (document.querySelector(".btn-secondary")) {
    tl.from(".btn-secondary", { x: 20, opacity: 0, duration: 0.6 }, "-=0.5");
}
if (document.querySelector(".btn-primary")) {
    tl.from(".btn-primary", { x: 20, opacity: 0, duration: 0.6 }, "<");
}

// 3. Customers Marquee
// The loop is a CSS animation (see _customers.scss), not a GSAP tween:
// a percent-based GSAP x value has to measure the marquee width, and
// measuring right after duplicating the logos forced a synchronous
// layout. CSS translateX percentages need no JavaScript measurement.
const initMarquee = () => {
    const marquee = document.getElementById('customersMarquee');
    if (!marquee || marquee.classList.contains('is-animated')) return;
    const fragment = document.createDocumentFragment();
    Array.from(marquee.children).forEach((logo) => {
        const clone = logo.cloneNode(true);
        clone.setAttribute('aria-hidden', 'true');
        fragment.appendChild(clone);
    });
    marquee.appendChild(fragment);
    marquee.classList.add('is-animated');
};

// ────────────────────────────────────────────────
// 4. Scroll-Linked Page Animations
// ────────────────────────────────────────────────

// Helper: per-element scrub entrance
const scrubEach = (elements, props, triggerEl, startBase, endBase, offsetPer) => {
    elements.forEach((el, i) => {
        gsap.from(el, Object.assign({}, props, {
            scrollTrigger: {
                trigger: triggerEl,
                start: 'top ' + (startBase - i * offsetPer) + '%',
                end: 'top ' + (endBase - i * offsetPer) + '%',
                scrub: true,
            }
        }));
    });
};

// ── 5. Scroll Logo Pieces — 6 independent pieces that reunite in the browser section ──
// DOM creation is split from trigger setup so initScrollAnimations can do
// every structural DOM write first and measure/create ScrollTriggers in
// the next frame, after the browser has laid the new nodes out. Measuring
// in the same task as the writes forced synchronous layouts (reflows).
const prepareScrollPieces = () => {
    // Read the pieces from the DOM to avoid duplication with HTML fallback
    const pieceElements = document.querySelectorAll('#reunitedLogoInner .reunited-piece');
    if (!pieceElements.length) return null;

    const pieces = Array.from(pieceElements).map(svg => {
        const poly = svg.querySelector('polygon');
        return {
            points: poly.getAttribute('points'),
            fill: poly.getAttribute('fill'),
            depth: svg.getAttribute('data-depth')
        };
    });

    // Create DOM for each floating piece
    const anchors = [];
    const bodies = [];
    const stages = [];

    pieces.forEach((p, i) => {
        const anchor = document.createElement('div');
        anchor.className = 'scroll-piece-anchor';
        anchor.setAttribute('data-piece', i);
        anchor.innerHTML =
            '<div class="scroll-piece-stage">' +
            '<div class="scroll-piece-body scroll-piece-body--depth-' + p.depth + '">' +
            '<svg viewBox="130 30 440 490" xmlns="http://www.w3.org/2000/svg">' +
            '<polygon points="' + p.points + '" fill="' + p.fill + '"/>' +
            '</svg>' +
            '</div>' +
            '<div class="scroll-piece-glow"></div>' +
            '</div>';
        document.body.appendChild(anchor);
        anchors.push(anchor);
        bodies.push(anchor.querySelector('.scroll-piece-body'));
        stages.push(anchor.firstElementChild);
    });



    // Hidden until all pieces have physically assembled in place
    const reunitedFloat = document.querySelector('.reunited-float');
    if (reunitedFloat) {
        gsap.set(reunitedFloat, { opacity: 0 });
    }

    return { anchors, bodies, stages, reunitedFloat };
};

const initScrollPieces = (browserShell, prepared) => {
    if (!prepared) return;
    const { anchors, bodies, stages, reunitedFloat } = prepared;

    // Piece introduction schedule:
    // Which section introduces each piece, and starting position
    const introSchedule = [
        { pieceIdx: 0, section: '.example-review', startX: '-20vw', startY: '30vh', rotation: -30 },
        { pieceIdx: 2, section: '.customers-section', startX: '80vw', startY: '60vh', rotation: 20 },
        { pieceIdx: 5, section: '.customers-section', startX: '-15vw', startY: '40vh', rotation: -15 },
        { pieceIdx: 1, section: '.example-review', startX: '85vw', startY: '55vh', rotation: 25 },
        { pieceIdx: 3, section: '.example-review', startX: '18vw', startY: '45vh', rotation: -20 },
        { pieceIdx: 4, section: '.community-section', startX: '82vw', startY: '35vh', rotation: 30 },
    ];

    // ── Per-piece scroll journeys ──
    // Store journey triggers so we can kill the scrubs when convergence fires
    const journeyTriggers = [];
    const logoPosition = reunitedFloat?.parentElement;
    const settledLogoY = -24;
    let targetScale = 5.6;
    let docLogoCenterX = 0;
    let docLogoCenterY = 0;
    if (logoPosition && browserShell) {
        const refreshLogoGeometry = () => {
            const rect = logoPosition.getBoundingClientRect();
            const shellRect = browserShell.getBoundingClientRect();
            const shellScale = gsap.getProperty(browserShell, 'scaleX');
            const shellY = gsap.getProperty(browserShell, 'y');
            const shellCenterX = shellRect.left + shellRect.width / 2;
            const shellCenterY = shellRect.top + shellRect.height / 2;
            const logoWidth = rect.width / shellScale;
            const scrollX = window.scrollX || document.documentElement.scrollLeft;
            const scrollY = window.scrollY || document.documentElement.scrollTop;

            targetScale = logoWidth / 50 || 5.6;
            docLogoCenterX = scrollX + shellCenterX + (rect.left + rect.width / 2 - shellCenterX) / shellScale;
            docLogoCenterY = scrollY + shellCenterY - shellY +
                (rect.top + rect.height / 2 - shellCenterY) / shellScale +
                settledLogoY * logoWidth / logoPosition.offsetWidth;
        };
        refreshLogoGeometry();
        ScrollTrigger.addEventListener('refreshInit', refreshLogoGeometry);

        // The responsive browser scale can still be transitioning during a resize refresh.
        const browserBody = logoPosition.closest('.browser-body-inner');
        browserBody?.addEventListener('transitionend', (event) => {
            if (event.target === browserBody && event.propertyName === 'scale') {
                ScrollTrigger.refresh();
            }
        });
    }

    const browserSection = document.querySelector('.browser');
    const sections = [
        '.customers-section',
        '.example-review',
        '.community-section',
        '.browser',
    ];

    introSchedule.forEach((intro) => {
        const { pieceIdx, section, startX, startY, rotation } = intro;
        const anchor = anchors[pieceIdx];
        const body = bodies[pieceIdx];
        const triggerEl = document.querySelector(section);
        if (!triggerEl) return;

        // Start at position, scale 1 (50px stage)
        gsap.set(anchor, { x: startX, y: startY, scale: 1 });
        gsap.set(body, { rotateY: rotation, rotateX: Math.random() * 910 - 5 });

        // Fade-in as intro section enters viewport
        gsap.to(anchor, {
            opacity: .8,
            scrollTrigger: {
                trigger: triggerEl,
                start: 'top 85%',
                end: 'top 50%',
                scrub: true,
            }
        });

        // Journey: drift toward browser section center,
        // growing from scale 1 (50px) to scale 5.6 (280px)
        const sectionIndex = sections.indexOf(section);
        const remainingSections = sections.slice(sectionIndex + 1);
        const steps = remainingSections.length + 1;

        // Each piece drifts to a unique orbit position around the browser area
        // so they remain visibly spread out — ready to swoop in from distinct directions.
        const orbitTargets = [
            { x: 35, y: 30 }, // piece 0: upper-left
            { x: 65, y: 30 }, // piece 1: upper-right
            { x: 70, y: 52 }, // piece 2: right
            { x: 60, y: 70 }, // piece 3: lower-right
            { x: 30, y: 52 }, // piece 4: left
            { x: 48, y: 22 }, // piece 5: top-center
        ];
        const orbit = orbitTargets[pieceIdx];

        const journey = gsap.timeline({
            scrollTrigger: {
                trigger: triggerEl,
                start: 'top 80%',
                endTrigger: '.browser',
                end: 'top 40%',
                scrub: true,
                invalidateOnRefresh: true,
            }
        });
        journeyTriggers.push(journey.scrollTrigger);

        for (let s = 0; s < steps; s++) {
            const progress = (s + 1) / steps;
            const targetX = parseFloat(startX) + (orbit.x - parseFloat(startX)) * progress;
            const targetY = parseFloat(startY) + (orbit.y - parseFloat(startY)) * progress;
            const wobbleX = Math.sin(pieceIdx * 1.5 + s * 2) * 5;
            const wobbleY = Math.cos(pieceIdx * 1.2 + s * 1.8) * 3;
            journey.to(anchor, {
                x: targetX + wobbleX + 'vw',
                y: targetY + wobbleY + 'vh',
                scale: () => 1 + progress * (targetScale - 1),
                duration: 1, ease: 'none',
            }, s > 0 ? '>' : 0);
            journey.to(body, {
                rotateY: rotation * (1 - progress),
                rotateX: (Math.random() * 6 - 3) * (1 - progress),
                duration: 1, ease: 'none',
            }, '<');
        }
    });
    const glassEls = Array.from(document.querySelectorAll('.glass, .glass--dark'));
    if (glassEls.length) {
        const updateBlurOnOverlap = () => {
            const visibleStages = stages.filter((stage, index) => Number(anchors[index].style.opacity) > 0);
            if (!visibleStages.length) return;

            const glassRects = glassEls.map(glass => glass.getBoundingClientRect());
            const overlaps = visibleStages.map(stage => {
                const rect = stage.getBoundingClientRect();
                return glassRects.some(glass => rect.left < glass.right && rect.right > glass.left &&
                    rect.top < glass.bottom && rect.bottom > glass.top);
            });

            // Read all geometry before writing filters to the stages.
            visibleStages.forEach((stage, index) => {
                const filter = overlaps[index] ? 'blur(2px)' : '';
                if (stage.style.filter !== filter) stage.style.filter = filter;
            });
        };
        gsap.ticker.add(updateBlurOnOverlap);
    }


    // ── Step 1: Reveal — pieces rise from background as browser section approaches ──
    if (browserSection) {
        ScrollTrigger.create({
            trigger: browserSection,
            start: 'top 85%',
            onEnter: () => {
                anchors.forEach(a => {
                    a.style.zIndex = '10';
                    const svg = a.querySelector('svg');
                    if (svg) gsap.to(svg, { opacity: 0.85, duration: 0.6, overwrite: true });
                });
            },
            onLeaveBack: () => {
                anchors.forEach(a => {
                    a.style.zIndex = '-1';
                    const svg = a.querySelector('svg');
                    if (svg) gsap.to(svg, { clearProps: 'opacity', duration: 0.6, overwrite: true });
                });
            }
        });
    }

    // ── Step 2: Convergence — fully scrubbed, high performance ──
    if (logoPosition && browserShell && browserSection) {
        const orbitTargets = [
            { x: 35, y: 30 }, { x: 65, y: 30 }, { x: 70, y: 52 },
            { x: 60, y: 70 }, { x: 30, y: 52 }, { x: 48, y: 22 }
        ];

        const startPositions = [];
        introSchedule.forEach((intro) => {
            const { pieceIdx, section } = intro;
            const steps = sections.slice(sections.indexOf(section) + 1).length + 1;
            const s = steps - 1;
            startPositions[pieceIdx] = {
                x: orbitTargets[pieceIdx].x + Math.sin(pieceIdx * 1.5 + s * 2) * 5,
                y: orbitTargets[pieceIdx].y + Math.cos(pieceIdx * 1.2 + s * 1.8) * 3,
            };
        });

        const logoEl = document.querySelector('.reunited-logo');
        const easeFn = gsap.parseEase('power2.inOut');
        const bounceFn = gsap.parseEase('bounce.out');

        ScrollTrigger.create({
            trigger: browserSection,
            start: 'top 40%',
            end: 'top 10%',
            scrub: true,
            onUpdate: (self) => {
                if (!logoEl) return;
                const progress = self.progress;
                const eased = easeFn(progress);

                const vw = window.innerWidth / 100;
                const vh = window.innerHeight / 100;
                const scrollY = window.scrollY || document.documentElement.scrollTop;
                const scrollX = window.scrollX || document.documentElement.scrollLeft;

                // Dynamically find viewport-relative position using fast O(1) math
                const logoCenterX = docLogoCenterX - scrollX;
                const logoCenterY = docLogoCenterY - scrollY;

                introSchedule.forEach(({ pieceIdx }) => {
                    const anchor = anchors[pieceIdx];
                    const body = bodies[pieceIdx];
                    const svg = anchor.querySelector('svg');
                    const glow = anchor.querySelector('.scroll-piece-glow');

                    const startX = startPositions[pieceIdx].x * vw;
                    const startY = startPositions[pieceIdx].y * vh;

                    const currentX = startX + (logoCenterX - startX) * eased;
                    const currentY = startY + (logoCenterY - startY) * eased;

                    let anchorOpacity = 1;
                    if (progress > 0.8) {
                        anchorOpacity = 1 - ((progress - 0.8) / 0.2);
                    }

                    anchor.style.position = 'fixed';
                    anchor.style.top = '0px';

                    gsap.set(anchor, {
                        x: currentX + 'px',
                        y: currentY + 'px',
                        scale: targetScale,
                        opacity: anchorOpacity,
                        zIndex: progress > 0.8 ? -1 : 10
                    });

                    gsap.set(body, { rotateY: 0, rotateX: 0 });

                    if (glow) gsap.set(glow, { opacity: 0.5 * (1 - progress) });
                    if (svg) gsap.set(svg, { opacity: 0.85 + 0.15 * progress });
                });

                let logoOpacity = progress > 0.8 ? (progress - 0.8) / 0.2 : 0;
                gsap.set(reunitedFloat, { opacity: logoOpacity });

                const bounced = bounceFn(progress);
                gsap.set(logoEl, {
                    scale: 0.94 + 0.06 * bounced,
                    y: settledLogoY - 40 * (1 - bounced)
                });
            }
        });
    }
};

const initScrollAnimations = () => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    // Phase 1: every structural DOM write. Creating ScrollTriggers and
    // reading geometry (phase 2) in the same task as these insertions
    // forced synchronous layouts, because each measurement had to flush
    // the pending DOM changes first.
    // ── Background Ambient Overlay ──
    const ambient = document.createElement('div');
    ambient.className = 'scroll-ambient';
    ambient.innerHTML =
        '<div class="scroll-orb scroll-orb--1"></div>' +
        '<div class="scroll-orb scroll-orb--2"></div>' +
        '<div class="scroll-orb scroll-orb--3"></div>';
    document.body.prepend(ambient);

    // ── Scroll Logo Pieces Journey ──
    const browserShell = document.querySelector('.browser-shell');
    const preparedPieces = prepareScrollPieces();

    // ── Hero Glass — Recession ──
    // Wraps #hero so GSAP recession doesn't conflict with hero-glass.js tilt.
    const hero = document.querySelector('#hero');
    let heroWrapper = null;
    if (hero) {
        heroWrapper = document.createElement('div');
        heroWrapper.className = 'hero-recession';
        hero.parentNode.insertBefore(heroWrapper, hero);
        heroWrapper.appendChild(hero);
    }

    // ── Section Dividers ──
    const dividers = [];
    document.querySelectorAll(
        '.customers-section, .example-review, .community-section'
    ).forEach((section) => {
        if (section.nextElementSibling && section.nextElementSibling.classList.contains('section-divider')) return;

        const divider = document.createElement('div');
        divider.className = 'section-divider';
        section.after(divider);
        dividers.push(divider);
    });

    // Phase 2: measure and create triggers after a full frame has been
    // rendered, once the browser has laid out the nodes inserted above
    // in its normal rendering pipeline instead of on demand inside this
    // task. A single requestAnimationFrame is not enough: its callback
    // runs before that frame's layout, so measuring there would still
    // force the layout. The nested callback runs in the following
    // frame, after the first frame's layout has completed.
    requestAnimationFrame(() => requestAnimationFrame(() => {
        gsap.to('.scroll-orb--1', {
            y: '-60vh', x: '15vw', scale: 1.4, opacity: 0.5,
            scrollTrigger: { trigger: 'body', start: 'top top', end: 'bottom bottom', scrub: true }
        });
        gsap.to('.scroll-orb--2', {
            y: '-40vh', x: '-20vw', scale: 0.8,
            scrollTrigger: { trigger: 'body', start: 'top top', end: 'bottom bottom', scrub: true }
        });
        gsap.to('.scroll-orb--3', {
            y: '-80vh', x: '10vw', scale: 1.2, opacity: 0.7,
            scrollTrigger: { trigger: 'body', start: 'top top', end: 'bottom bottom', scrub: true }
        });

        initScrollPieces(browserShell, preparedPieces);

        // Uses gsap.to (NOT gsap.from) — hero starts at full opacity/scale,
        // only recedes AFTER user scrolls past center.
        if (heroWrapper) {
            gsap.to(heroWrapper, {
                scale: 0.92, opacity: 1, y: -40,
                scrollTrigger: {
                    trigger: heroWrapper,
                    start: 'bottom 30%',  // recession begins when bottom of hero reaches 60% viewport
                    end: 'bottom top',
                    scrub: true,
                }
            });
        }

        // ── Customers Section ──
        const customersSection = document.querySelector('.customers-section');
        if (customersSection) {
            gsap.from('.customers-title', {
                y: 30, opacity: 0,
                scrollTrigger: { trigger: customersSection, start: 'top 90%', end: 'top 55%', scrub: true }
            });
        }

        // ── Community Section ──
        const communitySection = document.querySelector('.community-section');
        if (communitySection) {
            const comHeaderEls = [
                communitySection.querySelector('.community-badge'),
                communitySection.querySelector('.community-title'),
                communitySection.querySelector('.community-subtitle') ||
                communitySection.querySelector('.capabilities-subtitle'),
            ].filter(Boolean);
            scrubEach(comHeaderEls, { y: 40, opacity: 0 }, communitySection, 88, 50, 4);

            const communityCards = document.querySelectorAll('.community-card');
            if (communityCards.length) {
                scrubEach(communityCards, { y: 60, opacity: 0, scale: 0.92 }, '.community-grid', 90, 40, 4);
            }
        }

        // ── Browser Section ──
        if (browserShell) {
            gsap.from(browserShell, {
                scale: 0.82, opacity: 0, y: 80,
                scrollTrigger: { trigger: '.browser', start: 'top 90%', end: 'top 30%', scrub: true }
            });
        }

        dividers.forEach((divider) => {
            gsap.from(divider, {
                opacity: 0, scaleX: 0.3,
                scrollTrigger: { trigger: divider, start: 'top 90%', end: 'top 70%', scrub: true }
            });
        });

        // The YAML disclosure moves downstream triggers without resizing the viewport.
        document.querySelector('.example-review details.example-manifest')?.addEventListener('toggle', () => {
            requestAnimationFrame(() => {
                // ScrollTrigger briefly resets scroll while measuring. Make that reset immediate.
                const root = document.documentElement;
                const scrollBehavior = root.style.scrollBehavior;
                root.style.scrollBehavior = 'auto';
                try {
                    ScrollTrigger.refresh();
                } finally {
                    root.style.scrollBehavior = scrollBehavior;
                }
            });
        });
    }));
};

const initScrollToTop = () => {
    const btn = document.getElementById("button-scroll-to-up");
    if (!btn) return;

    const updateButtonVisibility = () => {
        if (window.scrollY > 100) {
            btn.classList.add("show");
        } else {
            btn.classList.remove("show");
        }
    };

    document.addEventListener("scroll", updateButtonVisibility, { passive: true });
    updateButtonVisibility();

    btn.addEventListener("click", (e) => {
        e.preventDefault();
        window.scrollTo({ top: 0, behavior: "smooth" });
    });
};

document.addEventListener("DOMContentLoaded", () => {
    // Measure first: creating the header ScrollTrigger after the DOM
    // writes below would force a synchronous layout to flush them.
    const header = document.querySelector(".site-header");
    if (header) {
        ScrollTrigger.create({
            start: "top -2",
            onEnter: () => header.classList.add("scrolled"),
            onLeaveBack: () => header.classList.remove("scrolled"),
        });
    }

    initScrollToTop();
    initMarquee();
});

window.addEventListener("load", () => {
    initScrollAnimations();
});
