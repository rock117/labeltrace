/**
 * 前端错误/告警日志。须能在浏览器控制台追溯；禁止只 toast 不记。
 * 字段尽量稳定，便于过滤：msg、path、status、code、err。
 */

type Fields = Record<string, unknown>

function serializeErr(err: unknown): unknown {
  if (err instanceof Error) {
    return {
      name: err.name,
      message: err.message,
      stack: err.stack,
      ...(err as { status?: number; code?: string }),
    }
  }
  return err
}

export function logError(
  msg: string,
  err?: unknown,
  fields?: Fields,
): void {
  // eslint-disable-next-line no-console -- 约定的排错出口
  console.error('[labeltrace]', msg, {
    ...fields,
    err: err !== undefined ? serializeErr(err) : undefined,
  })
}

export function logWarn(
  msg: string,
  err?: unknown,
  fields?: Fields,
): void {
  // eslint-disable-next-line no-console -- 约定的排错出口
  console.warn('[labeltrace]', msg, {
    ...fields,
    err: err !== undefined ? serializeErr(err) : undefined,
  })
}
