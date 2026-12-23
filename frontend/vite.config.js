import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv, searchForWorkspaceRoot } from 'vite'
import vue from '@vitejs/plugin-vue'

// A browser downloads about six files at a time over HTTP/1.1, so a screen split
// into a dozen small files holds up its own data. Smaller ones are joined to
// another file wherever that changes nothing else.
const SMALLEST_FILE = 20000
// What the two post pages share, partly with a few other screens: one file, not six.
const POST_PARTS = new RegExp([
  '/src/(media|ai)/',
  '/src/tags/(TagInput|TagSearchMenu|TagSidebar)\\.vue',
  '/src/post/(PostPageFrame\\.vue|PostInfoSection\\.vue|usePostFrameLayout\\.js|usePostPageFormat\\.js|sourceLinks\\.js)',
].join('|'))

// The screens a visit usually opens on, by the address that opens them.
const OPENING_SCREENS = [
  { path: '^/$', view: 'src/gallery/HomeView.vue' },
  { path: '^/post/', view: 'src/post/PostView.vue' },
]

// The browser only learns which code a screen needs once the main script runs.
// This puts the file names of the opening screens into index.html, so theirs
// download next to the main script instead of after it.
function preloadOpeningScreen() {
  return {
    name: 'preload-opening-screen',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(html, { bundle }) {
        const chunks = Object.values(bundle).filter((file) => file.type === 'chunk')
        const entryFiles = filesOf(chunks.find((chunk) => chunk.isEntry), bundle)
        const screens = OPENING_SCREENS.map(({ path, view }) => {
          const chunk = chunks.find((entry) => entry.moduleIds.some((id) => id.replaceAll('\\', '/').endsWith(view)))
          if (!chunk) throw new Error(`preload-opening-screen: no chunk for ${view}`)
          return [path, [...filesOf(chunk, bundle)].filter((file) => !entryFiles.has(file))]
        })
        // Before the stylesheet: a script after one waits until it has loaded.
        const script = `<script>(${addPreloads})(${JSON.stringify(screens)})</script>`
        return html.replace('<link rel="stylesheet"', () => `${script}\n    <link rel="stylesheet"`)
      },
    },
  }
}

function filesOf(chunk, bundle, found = new Set()) {
  if (!chunk || found.has(chunk.fileName)) return found
  found.add(chunk.fileName)
  for (const css of chunk.viteMetadata?.importedCss || []) found.add(css)
  for (const name of chunk.imports) filesOf(bundle[name], bundle, found)
  return found
}

// Runs in the page, as text: it may use nothing from this file.
function addPreloads(screens) {
  const screen = screens.find(([path]) => new RegExp(path).test(location.pathname))
  for (const file of screen ? screen[1] : []) {
    const link = document.createElement('link')
    if (file.endsWith('.css')) {
      link.rel = 'preload'
      link.as = 'style'
      link.crossOrigin = '' // As Vite asks for it later: otherwise it is fetched twice.
    } else {
      link.rel = 'modulepreload'
    }
    link.href = `/${file}`
    document.head.append(link)
  }
}

// jsdom loads parse5 with require(), and the parse5 without known holes is an ES module.
// Node allows that by itself from 20.19 and 22.12 on; before, it has to be told.
const REQUIRE_MODULES = process.features.require_module
  ? []
  : ['--experimental-require-module', '--disable-warning=ExperimentalWarning']

export default defineConfig(({ mode }) => {
  // Backend address for the dev /api proxy. Defaults to :8772; override by
  // setting VITE_BACKEND (env var or a gitignored frontend/.env.local or
  // .env.development.local file). Must match the backend's NEKO_PORT.
  const env = loadEnv(mode, process.cwd(), '')
  const backend = env.VITE_BACKEND || 'http://127.0.0.1:8772'
  const frontendPort = Number(env.VITE_FRONTEND_PORT || env.NEKO_FRONTEND_PORT || 5173)

  return {
    plugins: [vue(), preloadOpeningScreen()],
    base: '/',
    build: {
      outDir: 'dist',
      assetsDir: 'assets',
      rollupOptions: {
        output: {
          experimentalMinChunkSize: SMALLEST_FILE,
          manualChunks: (id) => (POST_PARTS.test(id.replaceAll('\\', '/')) ? 'post-parts' : undefined),
          // Without this, Vue itself would move into post-parts with the files that import it.
          onlyExplicitManualChunks: true,
        },
      },
    },
    test: {
      execArgv: REQUIRE_MODULES,
      // Vitest leaves out a file whose worker needs over a minute to start, as happens on a busy
      // machine when one starts on every core. Half as many are not slower.
      maxWorkers: '50%',
      testTimeout: 20_000,
      hookTimeout: 20_000,
    },
    server: {
      // src/boorus/sites/importRules.js imports browser-extension/shared/booru-import-rules.js,
      // the one copy of the booru import rules both clients load.
      fs: {
        allow: [
          searchForWorkspaceRoot(process.cwd()),
          fileURLToPath(new URL('../browser-extension/shared/booru-import-rules.js', import.meta.url)),
        ],
      },
      port: frontendPort,
      strictPort: true,
      proxy: {
        '/api': {
          target: backend,
          changeOrigin: false,
          secure: false,
          ws: true,
          timeout: 600000,
          proxyTimeout: 600000,
          configure: (proxy, _options) => {
            proxy.on('error', (err, req, res) => {
              console.error('Proxy error for', req.url, ':', err.message)
              if (res && !res.headersSent) {
                res.writeHead(503, { 'Content-Type': 'application/json' })
                res.end(JSON.stringify({
                  detail: `Backend connection failed (${backend}). Ensure the backend is running.`,
                }))
              }
            })
            proxy.on('proxyReq', (proxyReq, req, _res) => {
              console.log('Proxying:', req.method, req.url, '->', backend)
            })
          },
        },
      },
    },
  }
})
