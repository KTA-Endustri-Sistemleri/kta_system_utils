function cloneSnapshot(snapshot) {
  if (snapshot === undefined) {
    return undefined;
  }
  if (snapshot === null || typeof snapshot !== "object") {
    return snapshot;
  }
  return JSON.parse(JSON.stringify(snapshot));
}

/**
 * Create a bounded undo/redo history stack storing deep-cloned snapshots.
 * @param {number} [maxSteps=50]
 */
export function createHistory(maxSteps = 50) {
  const limit = Math.max(1, Number(maxSteps) || 50);
  let stack = [];
  let cursor = -1;

  function clear(initial) {
    if (initial === undefined) {
      stack = [];
      cursor = -1;
    } else {
      stack = [cloneSnapshot(initial)];
      cursor = 0;
    }
  }

  function push(snapshot) {
    if (cursor < stack.length - 1) {
      stack = stack.slice(0, cursor + 1);
    }
    stack.push(cloneSnapshot(snapshot));
    while (stack.length > limit + 1) {
      stack.shift();
    }
    cursor = stack.length - 1;
  }

  function canUndo() {
    return cursor > 0;
  }

  function canRedo() {
    return cursor >= 0 && cursor < stack.length - 1;
  }

  function undo() {
    if (!canUndo()) {
      return null;
    }
    cursor -= 1;
    return cloneSnapshot(stack[cursor]);
  }

  function redo() {
    if (!canRedo()) {
      return null;
    }
    cursor += 1;
    return cloneSnapshot(stack[cursor]);
  }

  return {
    push,
    undo,
    redo,
    canUndo,
    canRedo,
    clear,
  };
}
