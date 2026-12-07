import { useCallback, useRef, useState } from "react";
import type { ItsPvBlock } from "../types/project";

function snapshot(block: ItsPvBlock): string {
  return JSON.stringify({ ...block, view: null });
}

export function useBlockHistory(block: ItsPvBlock, onChange: (next: ItsPvBlock) => void) {
  const past = useRef<ItsPvBlock[]>([]);
  const future = useRef<ItsPvBlock[]>([]);
  const committed = useRef(block);
  const [rev, setRev] = useState(0);

  if (block.id !== committed.current.id) {
    committed.current = block;
    past.current = [];
    future.current = [];
  }

  const commit = useCallback(
    (next: ItsPvBlock) => {
      const snap = snapshot(next);
      if (snap === snapshot(committed.current)) {
        onChange({ ...next, view: next.view ?? block.view });
        return;
      }
      past.current.push({ ...committed.current, view: block.view });
      if (past.current.length > 80) past.current.shift();
      future.current = [];
      committed.current = next;
      onChange(next);
      setRev((n) => n + 1);
    },
    [block.view, onChange],
  );

  const undo = useCallback(() => {
    const prev = past.current.pop();
    if (!prev) return;
    future.current.push({ ...committed.current, view: block.view });
    committed.current = prev;
    onChange({ ...prev, view: block.view });
    setRev((n) => n + 1);
  }, [block.view, onChange]);

  const redo = useCallback(() => {
    const nxt = future.current.pop();
    if (!nxt) return;
    past.current.push({ ...committed.current, view: block.view });
    committed.current = nxt;
    onChange({ ...nxt, view: block.view });
    setRev((n) => n + 1);
  }, [block.view, onChange]);

  return {
    commit,
    undo,
    redo,
    canUndo: past.current.length > 0,
    canRedo: future.current.length > 0,
    rev,
  };
}
