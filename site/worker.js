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
    return env.ASSETS.fetch(req);
  },
};
