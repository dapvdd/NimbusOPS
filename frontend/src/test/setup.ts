import "@testing-library/jest-dom";

// Node's experimental Web Storage global (Node 22+/26) shadows the jsdom
// environment: `localStorage` is undefined unless --localstorage-file is
// given, and the global `Storage` constructor is Node's, not jsdom's, so
// spies on Storage.prototype never reach sessionStorage. Repair the test
// environment only when it is actually broken; real browsers and older
// Node versions keep their native storage untouched.
class MemoryStorage implements Storage {
  private store = new Map<string, string>();

  get length(): number {
    return this.store.size;
  }

  clear(): void {
    this.store.clear();
  }

  getItem(key: string): string | null {
    return this.store.get(String(key)) ?? null;
  }

  key(index: number): string | null {
    return [...this.store.keys()][index] ?? null;
  }

  removeItem(key: string): void {
    this.store.delete(String(key));
  }

  setItem(key: string, value: string): void {
    this.store.set(String(key), String(value));
  }
}

if (typeof localStorage === "undefined") {
  Object.defineProperty(globalThis, "localStorage", {
    value: new MemoryStorage(),
    configurable: true,
    writable: true,
  });
}

try {
  const jsdomStorage = sessionStorage?.constructor;
  if (jsdomStorage && globalThis.Storage !== jsdomStorage) {
    Object.defineProperty(globalThis, "Storage", {
      value: jsdomStorage,
      configurable: true,
      writable: true,
    });
  }
} catch {
  // sessionStorage unavailable: leave globals as-is.
}
