/**
 * Multi-player Cursors Animation
 * Displays animated cursors, social-proof indicators, and live activity states.
 */

(function() {
  'use strict';

  const SITE_ROOT = new URL('../', document.currentScript.src);
  const cursorUrl = (file) => new URL('images/cursors/' + file, SITE_ROOT).href;

  const CURSORS = [
    // { src: cursorUrl('cursor-1.svg'), name: 'Aditya', role: 'Platform Team' },
    { src: cursorUrl('cursor-2.svg'), name: 'Jorge', role: '' },
    // { src: cursorUrl('cursor-3.svg'), name: 'Sarah', role: 'Cloud Architect' },
    { src: cursorUrl('cursor-4.svg'), name: 'Ryan', role: '' },
    { src: cursorUrl('cursor-5.svg'), name: 'Lin', role: '' }
  ];

  const ACTIVITY_MESSAGES = [
    'linked services',
    'added external AI gateway',
    'commented on "zone c" topology',
    'updated labels',
    'synced changes',
    'commented on design',
    'allowed 443/tcp in firewall',
    'deployed to staging',
    'opened pull request with latest changes',
    'established terminal session on pod/nginx-a3f'
  ];

  const SOCIAL_PROOF_DEFAULTS = {
    online: 24
  };

  const SOCIAL_PROOF_LABELS = {
    online: 'online now'
  };

  const ANIMATION_DURATION = 3000;
  const ANIMATION_INTERVAL = 6000;
  const CURSOR_SIZE = 50;
  const EDGE_PADDING = 20;
  const MIN_INTERVAL_FACTOR = 0.6;
  const MAX_INTERVAL_FACTOR = 1.4;
  const SOCIAL_PROOF_INTERVAL = 3600;
  const SOCIAL_PROOF_ACTIVITY_INTERVAL = 4200;
  const ACTIVITY_HIDE_DELAY = 1800;
  const runtimeStateByContainer = new WeakMap();
  const runtimeStates = new Set();
  let hasVisibilityListener = false;
  let visibilityChangeHandler = null;

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function getRandomInterval() {
    const min = ANIMATION_INTERVAL * MIN_INTERVAL_FACTOR;
    const max = ANIMATION_INTERVAL * MAX_INTERVAL_FACTOR;
    return Math.floor(Math.random() * (max - min + 1)) + min;
  }

  function getRandomPosition(container) {
    const rect = container.getBoundingClientRect();
    const width = rect.width;
    const height = rect.height;

    const minX = EDGE_PADDING;
    const minY = EDGE_PADDING;
    const maxX = Math.max(minX, width - CURSOR_SIZE - EDGE_PADDING);
    const maxY = Math.max(minY, height - CURSOR_SIZE - EDGE_PADDING);

    return {
      x: Math.floor(Math.random() * (maxX - minX + 1)) + minX,
      y: Math.floor(Math.random() * (maxY - minY + 1)) + minY
    };
  }

  function isElementPartiallyVisible(element) {
    if (!element || !document.documentElement) return false;

    const rect = element.getBoundingClientRect();
    const viewWidth = window.innerWidth || document.documentElement.clientWidth;
    const viewHeight = window.innerHeight || document.documentElement.clientHeight;

    return rect.bottom > 0 && rect.right > 0 && rect.top < viewHeight && rect.left < viewWidth;
  }

  function setCursorPosition(element, pos, duration) {
    if (!element) return;

    if (duration && duration > 0) {
      element.style.transition = `transform ${duration}ms ease`;
      window.setTimeout(() => {
        element.style.transition = '';
      }, duration);
    }

    element.style.transform = `translate(${pos.x}px, ${pos.y}px)`;
    element.dataset.x = String(pos.x);
    element.dataset.y = String(pos.y);
  }

  function createCursorElement(cursorData) {
    const wrapper = document.createElement('div');
    wrapper.className = 'multi-cursor';
    wrapper.setAttribute('aria-hidden', 'true');
    wrapper.dataset.name = cursorData.name;

    const img = document.createElement('img');
    img.src = cursorData.src;
    img.alt = cursorData.name;

    const meta = document.createElement('div');
    meta.className = 'multi-cursor__meta';

    const role = document.createElement('span');
    role.className = 'multi-cursor__role';
    role.textContent = cursorData.role;

    const activity = document.createElement('span');
    activity.className = 'multi-cursor__activity';
    activity.textContent = 'active now';

    meta.appendChild(role);
    meta.appendChild(activity);
    wrapper.appendChild(img);
    wrapper.appendChild(meta);

    return wrapper;
  }

  function parseSocialProofConfig(config) {
    if (!config || typeof config !== 'string') {
      return { ...SOCIAL_PROOF_DEFAULTS };
    }

    const parsed = { ...SOCIAL_PROOF_DEFAULTS };
    const entries = config.split(';');

    entries.forEach((entry) => {
      const parts = entry.split('=');
      if (parts.length !== 2) return;

      const key = parts[0].trim();
      const value = Number(parts[1].trim());
      if (!key || Number.isNaN(value)) return;

      if (Object.prototype.hasOwnProperty.call(parsed, key)) {
        parsed[key] = value;
      }
    });

    return parsed;
  }

  function initSocialProof(surface, config) {
    if (!surface) return null;

    let panel = surface.querySelector('.cursor-social-proof');
    if (!panel) {
      panel = document.createElement('div');
      panel.className = 'cursor-social-proof';
      panel.setAttribute('aria-live', 'polite');
      surface.appendChild(panel);
    }

    const metrics = parseSocialProofConfig(config);
    panel.innerHTML = '';

    const pills = {};
    Object.keys(metrics).forEach((metricKey) => {
      const pill = document.createElement('div');
      pill.className = 'cursor-proof-pill';
      pill.dataset.metric = metricKey;

      const value = document.createElement('span');
      value.className = 'cursor-proof-pill__value';
      value.textContent = String(metrics[metricKey]);

      const label = document.createElement('span');
      label.className = 'cursor-proof-pill__label';
      label.textContent = SOCIAL_PROOF_LABELS[metricKey] || metricKey;

      pill.appendChild(value);
      pill.appendChild(label);
      panel.appendChild(pill);
      pills[metricKey] = pill;
    });

    const activity = document.createElement('div');
    activity.className = 'cursor-proof-activity';
    panel.appendChild(activity);

    return {
      metrics,
      pills,
      activity
    };
  }

  function updateSocialProofMetric(state, key, nextValue) {
    if (!state || !state.pills[key]) return;

    state.metrics[key] = nextValue;
    const valueNode = state.pills[key].querySelector('.cursor-proof-pill__value');
    if (!valueNode) return;

    valueNode.textContent = String(nextValue);
    state.pills[key].classList.add('is-updating');
    window.setTimeout(() => {
      state.pills[key].classList.remove('is-updating');
    }, 500);
  }

  function updateSocialProofActivity(state, message) {
    if (!state || !state.activity) return;

    state.activity.textContent = message;
    state.activity.classList.add('is-live');
    window.setTimeout(() => {
      state.activity.classList.remove('is-live');
    }, 900);
  }

  function scheduleSocialProofUpdates(state) {
    if (!state) return;

    // Clear any existing interval to avoid multiple timers and potential leaks.
    if (state.socialProofIntervalId) {
      window.clearInterval(state.socialProofIntervalId);
      state.socialProofIntervalId = null;
    }

    state.socialProofIntervalId = window.setInterval(() => {
      const onlineDelta = Math.floor(Math.random() * 5) - 2;

      updateSocialProofMetric(state, 'online', clamp(state.metrics.online + onlineDelta, 8, 99));
    }, SOCIAL_PROOF_INTERVAL);
  }

  function clearSocialProofUpdates(state) {
    if (!state || !state.socialProofIntervalId) return;
    window.clearInterval(state.socialProofIntervalId);
    state.socialProofIntervalId = null;
  }
  function showCursorActivity(cursorElement, message) {
    if (!cursorElement || !message) return;

    const activityNode = cursorElement.querySelector('.multi-cursor__activity');
    if (!activityNode) return;

    activityNode.textContent = message;
    activityNode.classList.add('is-visible');

    window.setTimeout(() => {
      activityNode.classList.remove('is-visible');
    }, ACTIVITY_HIDE_DELAY);
  }

  function animateCursor(container, element, allCursors) {
    const pos = getRandomPosition(container);
    setCursorPosition(element, pos, ANIMATION_DURATION);

    if (allCursors.length > 0 && Math.random() > 0.65) {
      const randomCursor = allCursors[Math.floor(Math.random() * allCursors.length)];
      const randomMessage = ACTIVITY_MESSAGES[Math.floor(Math.random() * ACTIVITY_MESSAGES.length)];
      showCursorActivity(randomCursor, randomMessage);
    }
  }

  function scheduleInitialCursorMovement(state, element) {
    if (!state || !state.isActive) return;

    const delay = getRandomInterval();
    const timerId = window.setTimeout(() => {
      state.cursorTimers.delete(element);
      scheduleCursorMovement(state, element);
    }, delay);

    state.cursorTimers.set(element, timerId);
  }

  function scheduleCursorMovement(state, element) {
    if (!state || !state.isActive) return;

    const { container, cursors } = state;
    if (!document.body.contains(container) || !document.body.contains(element)) return;

    animateCursor(container, element, cursors);

    const nextDelay = getRandomInterval();
    const timerId = window.setTimeout(() => {
      state.cursorTimers.delete(element);
      scheduleCursorMovement(state, element);
    }, nextDelay);
    state.cursorTimers.set(element, timerId);
  }

  function startSocialProofActivityUpdates(state) {
    if (!state || !state.socialProofState || state.socialProofActivityIntervalId) return;

    state.socialProofActivityIntervalId = window.setInterval(() => {
      const message = ACTIVITY_MESSAGES[Math.floor(Math.random() * ACTIVITY_MESSAGES.length)];
      updateSocialProofActivity(state.socialProofState, message);
    }, SOCIAL_PROOF_ACTIVITY_INTERVAL);
  }

  function clearSocialProofActivityUpdates(state) {
    if (!state || !state.socialProofActivityIntervalId) return;
    window.clearInterval(state.socialProofActivityIntervalId);
    state.socialProofActivityIntervalId = null;
  }

  function maybeRemoveSharedVisibilityListener() {
    if (!hasVisibilityListener) return;
    if (runtimeStates.size > 0) return;
    if (!visibilityChangeHandler) return;

    document.removeEventListener('visibilitychange', visibilityChangeHandler);
    visibilityChangeHandler = null;
    hasVisibilityListener = false;
  }

  function ensureSharedVisibilityListener() {
    if (hasVisibilityListener) return;

    // This script has a page-level lifecycle, so a single shared listener is sufficient.
    visibilityChangeHandler = () => {
      runtimeStates.forEach((state) => {
        if (state && typeof state.updateLoopState === 'function') {
          state.updateLoopState();
        }
      });
    };
    document.addEventListener('visibilitychange', visibilityChangeHandler);
    hasVisibilityListener = true;
  }

  function startAnimationLoops(state) {
    if (!state || state.isActive) return;

    state.isActive = true;
    state.cursors.forEach((cursorElement) => {
      scheduleInitialCursorMovement(state, cursorElement);
    });

    if (state.socialProofState) {
      scheduleSocialProofUpdates(state.socialProofState);
      startSocialProofActivityUpdates(state);
    }
  }

  function stopAnimationLoops(state) {
    if (!state || !state.isActive) return;

    state.isActive = false;
    state.cursorTimers.forEach((timerId) => {
      window.clearTimeout(timerId);
    });
    state.cursorTimers.clear();

    if (state.socialProofState) {
      clearSocialProofUpdates(state.socialProofState);
      clearSocialProofActivityUpdates(state);
    }
  }

  function initCursors(container, cursorIndices = [0, 1]) {
    if (!container) return;
    // Keep init idempotent in case this function is called more than once for the same container.
    if (runtimeStateByContainer.has(container)) return;

    const cursors = [];
    const surface = container.closest('.canvas-preview') || container.parentElement || container;
    const runtimeState = {
      container,
      cursors,
      cursorTimers: new Map(),
      socialProofState: null,
      socialProofActivityIntervalId: null,
      isActive: false,
      intersectionObserver: null,
      updateLoopState: null
    };

    runtimeStateByContainer.set(container, runtimeState);
    runtimeStates.add(runtimeState);

    cursorIndices.forEach((index) => {
      if (index >= CURSORS.length) return;

      const cursorData = CURSORS[index];
      const cursorElement = createCursorElement(cursorData);
      container.appendChild(cursorElement);
      cursors.push(cursorElement);

      setCursorPosition(cursorElement, getRandomPosition(container));
    });

    const socialProofState = initSocialProof(surface, container.getAttribute('data-social-proof'));
    runtimeState.socialProofState = socialProofState;
    if (socialProofState) {
      updateSocialProofActivity(socialProofState, 'Live collaboration is active');
    }

    const hasIntersectionObserver = 'IntersectionObserver' in window;
    let containerInView = isElementPartiallyVisible(container);
    runtimeState.updateLoopState = () => {
      const containerIsMounted = document.body.contains(container);
      if (!containerIsMounted) {
        stopAnimationLoops(runtimeState);
        if (runtimeState.intersectionObserver) {
          runtimeState.intersectionObserver.disconnect();
          runtimeState.intersectionObserver = null;
        }
        runtimeStates.delete(runtimeState);
        runtimeStateByContainer.delete(container);
        maybeRemoveSharedVisibilityListener();
        return;
      }

      const shouldRun = containerInView && !document.hidden;
      if (shouldRun) {
        startAnimationLoops(runtimeState);
      } else {
        stopAnimationLoops(runtimeState);
      }
    };

    if (hasIntersectionObserver) {
      runtimeState.intersectionObserver = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          if (entry.target !== container) return;
          containerInView = entry.isIntersecting;
          runtimeState.updateLoopState();
        });
      }, { threshold: 0.1 });

      runtimeState.intersectionObserver.observe(container);
    }

    ensureSharedVisibilityListener();
    runtimeState.updateLoopState();
  }

  function init() {
    const containers = document.querySelectorAll('[data-cursors]');

    containers.forEach((container) => {
      const cursorIndices = container.getAttribute('data-cursors')
        .split(',')
        .map(i => parseInt(i.trim(), 10))
        .filter(i => !isNaN(i));

      if (cursorIndices.length > 0) {
        initCursors(container, cursorIndices);
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  window.MultiPlayerCursors = {
    init: init,
    initCursors: initCursors
  };
})();
