const POLICY = /*由 policy_sync.py show --json 注入*/ {};

function R(role) {
  // 注入源已校验所有 Haiku 角色的强度为 high。
  const { family, effort } = POLICY[role];
  return { model: family, effort };
}

const CAPC = 50;
let MAXC = CAPC, running = 0, okStreak = 0;
const waiters = [];

function wake() {
  while (running < MAXC && waiters.length) {
    running++;
    waiters.shift()();
  }
}

async function A(role, prompt, opts) {
  const options = { ...opts, ...R(role) };
  for (let attempt = 0; attempt < 3; attempt++) {
    if (running >= MAXC) await new Promise(resolve => waiters.push(resolve));
    else running++;
    let result = null;
    try {
      result = await agent(prompt, attempt
        ? { ...options, label: `${options.label}~r${attempt}` }
        : options);
    } catch {
      result = null;
    }
    running--;
    if (result !== null) {
      if (++okStreak >= 10 && MAXC < CAPC) {
        MAXC = Math.min(CAPC, MAXC * 2);
        okStreak = 0;
        log(`并发恢复到 ${MAXC}`);
      }
      wake();
      return result;
    }
    okStreak = 0;
    const before = MAXC;
    MAXC = Math.max(Math.ceil(CAPC / 4), Math.floor(MAXC / 2));
    if (MAXC !== before) log(`疑似限流，并发临时降到 ${MAXC}`);
    wake();
  }
  return null;
}
