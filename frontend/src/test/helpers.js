/** Build a fake (unsigned) JWT for client-side decode tests. */
export function makeJwt({ sub = "user-1", exp } = {}) {
  const expSec = exp ?? Math.floor(Date.now() / 1000) + 3600;
  const enc = (obj) =>
    btoa(JSON.stringify(obj)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
  return `${enc({ alg: "HS256", typ: "JWT" })}.${enc({ sub, exp: expSec })}.signature`;
}
