type LogFields = Record<string, unknown>;

const PREFIX = "[svetlyachok]";

const isDev = (): boolean => {
  try {
    return Boolean(import.meta.env.DEV);
  } catch {
    return false;
  }
};

const noop = (): void => {};

const make =
  (level: "debug" | "info" | "warn" | "error") =>
  (msg: string, fields?: LogFields): void => {
    if (!isDev()) return;
    // eslint-disable-next-line no-console
    const target = console[level] ?? console.log;
    if (fields !== undefined) {
      target(`${PREFIX} ${msg}`, fields);
    } else {
      target(`${PREFIX} ${msg}`);
    }
  };

export const log = {
  debug: isDev() ? make("debug") : noop,
  info: isDev() ? make("info") : noop,
  warn: isDev() ? make("warn") : noop,
  error: isDev() ? make("error") : noop,
};
