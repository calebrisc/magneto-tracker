// Download front door for Magneto Tracker. /download → latest release exe.
const UA = { "User-Agent": "magneto-tracker-site", "Accept": "application/vnd.github+json" };

async function latest(env) {
  const cache = caches.default;
  const key = new Request(`https://cache.local/latest/${env.GH_REPO}`);
  let hit = await cache.match(key);
  if (hit) return hit.json();
  const r = await fetch(`https://api.github.com/repos/${env.GH_REPO}/releases/latest`, { headers: UA });
  if (!r.ok) return null;
  const rel = await r.json();
  const asset = (rel.assets || []).find(a => a.name === env.ASSET_NAME);
  const info = {
    version: rel.tag_name,
    published: rel.published_at,
    url: asset ? asset.browser_download_url : null,
    size: asset ? asset.size : null,
    notes: rel.body || "",
  };
  if (info.url) await cache.put(key, new Response(JSON.stringify(info), {
    headers: { "content-type": "application/json", "cache-control": "max-age=300" },
  }));
  return info;
}

export default {
  async fetch(req, env) {
    const { pathname } = new URL(req.url);
    if (pathname === "/download") {
      const info = await latest(env);
      if (!info || !info.url) return new Response("No build published yet — check back soon.", { status: 503 });
      return Response.redirect(info.url, 302);
    }
    if (pathname === "/api/latest") {
      const info = await latest(env);
      return Response.json(info || { version: null, url: null });
    }
    if (pathname === "/upload" && req.method === "PUT") {
      // Match-data sharing, opt-in in the app's Setup screen. One file per request,
      // stored as <player>/<file> in R2. Shared app key keeps randoms out.
      if (!env.UPLOAD_KEY || req.headers.get("x-magneto-key") !== env.UPLOAD_KEY)
        return new Response("unauthorized", { status: 401 });
      const clean = s => (s || "anon").replace(/[^a-z0-9_.-]/gi, "").slice(0, 80);
      const tag = clean(req.headers.get("x-magneto-player"));
      const name = clean(req.headers.get("x-magneto-file"));
      if (Number(req.headers.get("content-length") || 0) > 100 * 1024 * 1024)
        return new Response("too big", { status: 413 });
      const key = `${tag}/${name}`;
      await env.UPLOADS.put(key, req.body);
      return Response.json({ ok: true, key });
    }
    if (pathname === "/upload/manifest") {
      // what's already stored for this player → the app skips re-sending those
      if (!env.UPLOAD_KEY || req.headers.get("x-magneto-key") !== env.UPLOAD_KEY)
        return new Response("unauthorized", { status: 401 });
      const tag = (req.headers.get("x-magneto-player") || "anon").replace(/[^a-z0-9_.-]/gi, "").slice(0, 80);
      const list = await env.UPLOADS.list({ prefix: tag + "/", limit: 1000 });
      return Response.json({ files: list.objects.map(o => o.key.slice(tag.length + 1)) });
    }
    return env.ASSETS.fetch(req);
  },
};
