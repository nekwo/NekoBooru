// The one list of what the Settings page contains: its groups, their sections
// and every setting, with the words the page shows and the words search knows.
//
// SettingItem.vue takes a setting's title and text from here and will not
// render an id that is missing, so a new setting starts as a row in this file
// and search finds it from then on.
//
//   hint       what a group holds; memberHint is what a regular account reads,
//              managedHint an admin of a server run by a container
//   scope      who a section affects: 'account', 'browser' or 'server'
//   saves      when a section's changes are kept: 'now', 'button' or 'bar'
//   adminOnly  on a section or a setting; regular accounts never get it, not
//              on the page and not through search
//   onManaged  'gone' on a section or a setting that a server run by a container
//              refuses, 'only' on one that is there on such a server alone
//   collapsed  starts closed: advanced, or long
//   more       the longer explanation, behind "More detail"
//   words      what people may type that the texts do not say
//   needs      the switch that has to be on before the setting is on the page

export const SETTINGS_GROUPS = [
  {
    id: 'account',
    title: 'Account',
    hint: 'Password, sharing, access tokens',
    sections: [
      {
        id: 'sharing',
        title: 'Account and sharing',
        scope: 'account',
        saves: 'button',
        settings: [
          {
            id: 'signed-in',
            title: 'Signed in as',
            description: 'If you forget your password, an admin can set a new one on the Users page.',
            words: 'username login log in profile reset user role admin forgotten',
          },
          {
            id: 'change-password',
            title: 'Change password',
            description: 'This signs you out everywhere else, also in the browser extension and the phone app. You stay signed in here.',
            words: 'new current old secret security sign out log out devices sessions',
          },
          {
            id: 'share-library',
            title: 'Share my library with',
            description: 'Your library is private. Ticked accounts can look at it but not change it.',
            words: 'private public friends people users access permission read-only family',
          },
          {
            id: 'shared-with-me',
            title: 'Shared with me',
            description: 'Libraries that other accounts let you look at.',
            words: 'friends people users access',
          },
        ],
      },
      {
        id: 'api-tokens',
        title: 'Access tokens',
        scope: 'account',
        saves: 'now',
        settings: [
          {
            id: 'api-tokens',
            title: 'API tokens',
            description: 'A token lets the browser extension or a script sign in as you without your password. Revoke one you no longer use.',
            words: 'key secret password login extension connect script generate revoke bearer',
          },
        ],
      },
    ],
  },
  {
    id: 'search',
    title: 'Search and tags',
    hint: 'Search box, booru sites',
    memberHint: 'Search box',
    sections: [
      {
        id: 'search-box',
        title: 'Search box',
        scope: 'browser',
        saves: 'now',
        settings: [
          {
            id: 'search-while-typing',
            title: 'Auto-search while typing',
            description: 'Show results as you type, without pressing Enter.',
            more: 'A half-typed tag searches for the best matching tag. With semantic search on, your words are searched exactly as typed, and you pick a suggestion with a click or with the arrow keys and Enter.',
            words: 'live instant prediction autocomplete automatic',
          },
          {
            id: 'given-names',
            title: 'Suggest characters by given name',
            description: 'Typing konata also suggests izumi_konata.',
            words: 'autocomplete character first name partial last name surname',
          },
        ],
      },
      {
        id: 'search-server',
        title: 'Smart search and booru sites',
        scope: 'server',
        saves: 'now',
        adminOnly: true,
        settings: [
          {
            id: 'semantic-search',
            title: 'Semantic search',
            description: 'Search in the AI descriptions of posts as well as their tags, so a phrase like “pink bikini” finds posts.',
            more: 'Only posts with a saved AI description can be found this way. Searching does not run a model.',
            words: 'qwen meaning phrase natural language description ai smart',
          },
          {
            id: 'booru-search',
            title: 'Enable booru search',
            description: 'Let every account search Danbooru, Gelbooru, Safebooru, e621 and Sankaku from the home page and import posts from them.',
            more: 'Searches for Danbooru, e621 and Sankaku go straight from each person’s browser to the site. Gelbooru and Safebooru searches go through this server. Gelbooru also needs the API credentials below. While this is off, nobody sees the source picker.',
            words: 'danbooru gelbooru safebooru e621 sankaku import remote sites source picker online',
          },
          {
            id: 'booru-suggest',
            title: 'Booru tag suggestions',
            description: 'While you type a tag, also suggest tags from Danbooru and Gelbooru that your library does not have yet.',
            more: 'The part of the tag you have typed is sent to those sites. A suggested tag keeps the category it has there, so a character is filed as a character.',
            words: 'autocomplete danbooru gelbooru online category privacy network',
          },
          {
            id: 'gelbooru-credentials',
            title: 'Gelbooru API credentials',
            description: 'Needed for Gelbooru searches and suggestions. Copy both values from Gelbooru: Account Options, API Access Credentials.',
            more: 'They are stored on this server and sent only to Gelbooru. The key is never shown here again.',
            words: 'key token password secret login user id account',
          },
        ],
      },
    ],
  },
  {
    id: 'uploads',
    title: 'Uploads',
    hint: 'Extension, video downloads',
    sections: [
      {
        id: 'extension',
        title: 'Browser extension uploads',
        scope: 'server',
        saves: 'button',
        adminOnly: true,
        intro: 'What the upload window starts with. You can still change it for each upload.',
        settings: [
          {
            id: 'extension-post-id',
            title: 'Add the post ID as a tag',
            description: 'For example twitter_2063698076431200361 or danbooru_12345.',
            words: 'tweet x twitter booru number source',
          },
          {
            id: 'extension-username',
            title: 'Add the X/Twitter username as a tag',
            description: 'For example twitter_user_username.',
            words: 'tweet artist account handle name',
          },
          {
            id: 'extension-page-url',
            title: 'Save the page address',
            description: 'Keeps a link to the page where you found the image or video.',
            words: 'source url link website tweet',
          },
          {
            id: 'extension-media-url',
            title: 'Save the file address when there is no page address',
            description: 'Uses the direct link to the image or video as the source instead.',
            words: 'source url link direct image media',
          },
          {
            id: 'extension-analysis',
            title: 'Save the AI description',
            description: 'Keeps what Qwen wrote about the picture, so semantic search can find it.',
            words: 'qwen semantic analysis rationale',
          },
        ],
      },
      {
        id: 'site-logins',
        title: 'Videos that need a login',
        scope: 'server',
        saves: 'now',
        adminOnly: true,
        settings: [
          {
            id: 'cookies',
            title: 'Cookies file',
            description: 'Lets the server download age-restricted or members-only videos, for example from X/Twitter, using your login there.',
            more: 'Export the file from your browser with an extension such as “Get cookies.txt LOCALLY”, then upload it here. It works like your login for that site, so it stays on this server and is used only for downloads.',
            words: 'cookie login sign in password yt-dlp youtube twitter nsfw age restricted private session',
          },
        ],
      },
      {
        id: 'video-downloader',
        title: 'Video downloader (yt-dlp)',
        scope: 'server',
        saves: 'button',
        adminOnly: true,
        onManaged: 'gone',
        collapsed: true,
        intro: 'yt-dlp fetches videos from pages on X/Twitter, YouTube, Reddit and similar sites. Links straight to a video file do not need it.',
        settings: [
          {
            id: 'ytdlp-status',
            title: 'Installed version',
            description: 'Update it when downloads from a site stop working. If only one site fails, check its login cookies first.',
            words: 'yt-dlp ytdlp update upgrade install latest python path broken download fails',
          },
          {
            id: 'ytdlp-policy',
            title: 'Update when the server starts',
            description: 'Sites change often, so the latest version usually works best.',
            words: 'yt-dlp ytdlp automatic auto startup',
          },
          {
            id: 'ytdlp-pinned',
            title: 'Fixed version',
            description: 'Go back to a version that worked when the latest one is broken.',
            words: 'yt-dlp ytdlp pinned pin rollback downgrade older',
          },
        ],
      },
    ],
  },
  {
    id: 'ai',
    title: 'AI tagging',
    hint: 'Models, accuracy, bulk tagging',
    memberHint: 'Bulk tagging, tagging styles',
    sections: [
      {
        id: 'ai-start',
        title: 'AI features',
        scope: 'server',
        saves: 'now',
        adminOnly: true,
        settings: [
          {
            id: 'ai-enabled',
            title: 'Enable AI features',
            description: 'Adds the AI Tag button to posts and lets uploads tag themselves. Pictures stay on this server unless you set up a remote worker.',
            words: 'auto tagging autotag automatic turn on off disable artificial intelligence',
          },
          {
            id: 'ai-runtime',
            title: 'AI software',
            description: 'The programs that run the models. They are a large extra download and not part of NekoBooru itself.',
            words: 'runtime install setup torch onnx cuda gpu nvidia cpu python packages',
            needs: 'ai-enabled',
            onManaged: 'gone',
          },
          {
            id: 'ai-status',
            title: 'Status',
            description: 'What is installed and ready right now.',
            words: 'gpu graphics card vram cuda torch onnx ffmpeg ready missing health',
            needs: 'ai-enabled',
          },
        ],
      },
      {
        id: 'ai-library',
        title: 'Tag your existing library',
        scope: 'account',
        settings: [
          {
            id: 'ai-bulk',
            title: 'Bulk tagging',
            description: 'Tag many of your posts in one go. Preview first: nothing changes until you apply the suggestions.',
            words: 'job batch all posts existing library untagged backfill estimate retag mass',
            needs: 'ai-enabled',
          },
        ],
      },
      {
        id: 'ai-models',
        title: 'Models',
        scope: 'server',
        saves: 'bar',
        adminOnly: true,
        settings: [
          {
            id: 'ai-model-list',
            title: 'Tagging models',
            description: 'Ticked models run on bulk jobs and automatic tagging. Each one has to be downloaded first.',
            more: 'More models find more tags but take longer. Models load by themselves when needed; loading one now only makes the first run faster, and unloading frees graphics memory.',
            words: 'model registry download delete load unload memory vram gpu weights default',
            needs: 'ai-enabled',
          },
          {
            id: 'hugging-face-token',
            title: 'Hugging Face token',
            description: 'Only needed for models that ask you to accept a licence first. Create one in your Hugging Face account.',
            more: 'It is stored on this server and used only to download models from Hugging Face.',
            words: 'key secret password login gated private licence license hf',
            needs: 'ai-enabled',
          },
        ],
      },
      {
        id: 'ai-profiles',
        title: 'Models for each tagging style',
        scope: 'server',
        saves: 'button',
        collapsed: true,
        intro: 'Which models are ticked when you choose a style on a post, an upload or in the extension. You can still change them for each run.',
        adminOnly: true,
        settings: [
          {
            id: 'ai-profiles',
            title: 'Tagging styles',
            description: 'Custom, Anime / Booru and Realistic each keep their own set.',
            words: 'profile defaults preset custom anime booru realistic photo model stack',
          },
        ],
      },
      {
        id: 'ai-changes',
        title: 'What AI may tag',
        scope: 'server',
        saves: 'bar',
        adminOnly: true,
        settings: [
          {
            id: 'ai-images',
            title: 'Images',
            description: 'Tag JPG, PNG, GIF and WebP posts.',
            words: 'pictures photos gif',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-videos',
            title: 'Videos',
            description: 'Tag videos from a few still frames, and from sound and on-screen text if those models are on.',
            words: 'movies clips frames audio',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-safety',
            title: 'Set the safety rating',
            description: 'Let AI change a post to safe, sketchy or unsafe when it is sure enough. This can lower a rating as well as raise it. When several models disagree, the middle opinion counts.',
            words: 'nsfw sfw rating adult explicit safe',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-similar',
            title: 'Copy tags from near-identical posts',
            description: 'Reuse the tags of the same picture already in your library, such as a resized or cropped copy.',
            more: 'It finds copies of one picture, not different drawings of the same character.',
            words: 'inherit duplicate similar variant hash phash',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-series',
            title: 'Booru series lookup',
            description: 'Add the series a recognised character belongs to. Sends the character’s name to Danbooru, or to Safebooru if that fails.',
            more: 'It only adds tags, never removes or replaces any. Each new character is looked up once and remembered until the server restarts.',
            words: 'copyright franchise show anime danbooru safebooru online network privacy',
            needs: 'ai-enabled',
          },
        ],
      },
      {
        id: 'ai-accuracy',
        title: 'Accuracy and limits',
        scope: 'server',
        saves: 'bar',
        adminOnly: true,
        collapsed: true,
        intro: 'The starting values suit most libraries. Confidence runs from 0 to 1: a higher number means fewer but surer tags. The Anime and Realistic styles bring their own confidence values and tag limit.',
        settings: [
          {
            id: 'ai-threshold-general',
            title: 'Confidence for general tags',
            description: 'Lower it if tags are missing, raise it if wrong tags appear. Usually 0.30 to 0.45.',
            words: 'threshold sensitivity noise wrong tags',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-threshold-character',
            title: 'Confidence for characters and series',
            description: 'Lower it if known characters are missed, raise it if wrong names appear. Usually 0.40 to 0.60.',
            words: 'threshold sensitivity copyright source name',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-threshold-sketchy',
            title: 'Confidence to mark a post sketchy',
            description: 'Raise it if ordinary posts are marked sketchy. Anything below 0.65 counts as 0.65.',
            words: 'threshold rating questionable sensitive nsfw safety',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-threshold-unsafe',
            title: 'Confidence to mark a post unsafe',
            description: 'Raise it if posts are wrongly marked unsafe.',
            words: 'threshold rating explicit nsfw adult safety',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-max-tags',
            title: 'Most tags per post',
            description: 'Raise it for richer search, lower it if posts get cluttered. 1 to 200.',
            words: 'maximum limit number count',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-light-cutoff',
            title: 'Counts as lightly tagged',
            description: 'Bulk tagging can target posts with this many tags or fewer.',
            words: 'cutoff bulk sparse untagged few',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-video-frames',
            title: 'Frames looked at per video',
            description: 'More frames catch more of the video but take longer. 1 to 8, spread evenly.',
            words: 'sampling stills visual tagger',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-similar-distance',
            title: 'How different a near-identical post may be',
            description: '0 means the same picture, 8 allows light crops and re-saves. Lower it if tags come from the wrong post.',
            words: 'similar distance duplicate hash hamming inherit phash',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-similar-min-tags',
            title: 'Tags a near-identical post must have',
            description: 'Posts with fewer tags than this are not copied from.',
            words: 'similar minimum duplicate inherit',
            needs: 'ai-enabled',
          },
        ],
      },
      {
        id: 'ai-descriptions',
        title: 'Descriptions and context (Qwen)',
        scope: 'server',
        saves: 'bar',
        adminOnly: true,
        collapsed: true,
        intro: 'Qwen is a larger model that looks at the whole picture, writes a description and adds context tags such as protest or meme_edit. It is slower and needs more graphics memory than the tagging models.',
        settings: [
          {
            id: 'qwen-enabled',
            title: 'Use Qwen by default',
            description: 'Runs the chosen version on imports, the AI Tag button, extension previews and bulk jobs.',
            words: 'semantic tags context political meme description',
            needs: 'ai-enabled',
          },
          {
            id: 'qwen-model',
            title: 'Qwen version',
            description: 'Pick one that fits your graphics card, then download it.',
            words: 'semantic backend gguf q4 q8 llama.cpp transformers vram gpu download model',
            needs: 'ai-enabled',
          },
          {
            id: 'qwen-save-analysis',
            title: 'Keep the description with the post',
            description: 'Needed for semantic search to find posts by description.',
            more: 'Saves the tags, safety rating, explanation, timings and Qwen’s full answer when tags are applied in the app, on import or by a bulk job.',
            words: 'save semantic analysis rationale store raw output',
            needs: 'ai-enabled',
          },
          {
            id: 'qwen-video',
            title: 'Look at several video frames',
            description: 'Two frames per second instead of a single middle frame. Better for action, but slower.',
            more: 'The frames are combined into one picture and Qwen looks at it once.',
            words: 'fps sampling contact sheet temporal',
            needs: 'ai-enabled',
          },
          {
            id: 'qwen-video-cap',
            title: 'Most video frames for Qwen',
            description: 'Used only when looking at several frames. 1 to 64.',
            words: 'cap limit maximum sampling',
            needs: 'ai-enabled',
          },
          {
            id: 'qwen-custom-prompt',
            title: 'Use my own instructions',
            description: 'When off, Qwen follows the built-in instructions.',
            words: 'semantic prompt custom default',
            needs: 'ai-enabled',
          },
          {
            id: 'qwen-prompt',
            title: 'Instructions for Qwen',
            description: 'Say what to look for and which tags to return. Write tags with underscores, like long_hair.',
            words: 'semantic prompt text customize restore default reset',
            needs: 'ai-enabled',
          },
        ],
      },
      {
        id: 'ai-compute',
        title: 'Where AI runs',
        scope: 'server',
        saves: 'bar',
        adminOnly: true,
        collapsed: true,
        settings: [
          {
            id: 'ai-device',
            title: 'Graphics card or processor',
            description: 'Automatic uses an NVIDIA graphics card if it can. Choose the processor to keep graphics memory free; it is slower.',
            more: '“Graphics card only” shows an error instead of falling back when the installed AI software has no graphics support.',
            words: 'gpu cpu cuda nvidia torch device vram hardware speed slow',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-remote',
            title: 'Run AI on another computer',
            description: 'Sends each picture or video to another NekoBooru that has the AI software, so this server stays light.',
            words: 'remote worker gpu server lan network offload machine',
            needs: 'ai-enabled',
          },
          {
            id: 'ai-remote-url',
            title: 'Worker address',
            description: 'The address of the other NekoBooru, for example http://192.168.1.50:8772.',
            words: 'remote url ip host gpu',
            needs: 'ai-remote',
          },
          {
            id: 'ai-remote-token',
            title: 'Worker token',
            description: 'A shared password. It must match NEKO_TAGGER_WORKER_TOKEN on the other computer.',
            more: 'It is stored on this server and sent only to the worker, with every file. The other computer requires one as soon as it accepts connections from the network.',
            words: 'remote key secret password',
            needs: 'ai-remote',
          },
        ],
      },
    ],
  },
  {
    id: 'server',
    title: 'Server',
    hint: 'Updates, storage, network',
    memberHint: 'Version and folders',
    managedHint: 'Network, version, folders',
    sections: [
      {
        id: 'updates',
        title: 'Updates and restart',
        scope: 'server',
        saves: 'button',
        adminOnly: true,
        onManaged: 'gone',
        settings: [
          {
            id: 'update-check',
            title: 'NekoBooru version',
            description: 'Checking asks GitHub for the newest release. Nothing is installed for you.',
            words: 'update upgrade new release latest installer download check',
          },
          {
            id: 'update-auto',
            title: 'Check for updates automatically',
            description: 'Looks when this page opens, at most twice a day.',
            words: 'auto automatic github',
          },
          {
            id: 'update-channel',
            title: 'Which releases to offer',
            description: 'Prereleases arrive earlier and are less tested.',
            words: 'channel beta stable prerelease off',
          },
          {
            id: 'update-source',
            title: 'Where releases come from',
            description: 'The GitHub owner and repository. Change it only if you build your own version.',
            words: 'github owner repository repo fork',
          },
          {
            id: 'restart',
            title: 'Restart NekoBooru',
            description: 'Needed after changing the network address. Everyone is disconnected for a moment.',
            words: 'reboot reload stop start shut down',
          },
        ],
      },
      {
        id: 'storage',
        title: 'Storage folder',
        scope: 'server',
        adminOnly: true,
        onManaged: 'gone',
        collapsed: true,
        settings: [
          {
            id: 'data-folder',
            title: 'Data folder',
            description: 'Where posts, thumbnails and the database are kept. Changing it copies everything to the new folder.',
            more: 'The new folder must be empty and on a drive with enough space. The old folder is left as it is.',
            words: 'directory path location drive disk move migrate storage library',
          },
        ],
      },
      {
        id: 'network',
        title: 'Network address',
        scope: 'server',
        saves: 'button',
        adminOnly: true,
        collapsed: true,
        intro: 'Changes here take effect after a restart. A wrong value can make NekoBooru unreachable.',
        settings: [
          {
            id: 'host',
            title: 'Listen on',
            description: '127.0.0.1 keeps NekoBooru on this computer. 0.0.0.0 lets phones and other computers on your network reach it.',
            words: 'host ip address lan network phone localhost bind remote access',
          },
          {
            id: 'port',
            title: 'Port',
            description: 'The number after the colon in NekoBooru’s address. Change it if another program already uses it.',
            words: 'number address url 8772 tcp',
          },
          {
            id: 'cors',
            title: 'Other websites allowed to connect',
            description: 'Addresses of web pages that may use this server, separated by commas. Add only ones you trust.',
            words: 'cors origins browser security allowed domain',
          },
          {
            id: 'dev-port',
            title: 'Development port',
            description: 'Only for working on NekoBooru’s own code. The installed app ignores it.',
            words: 'vite frontend developer source',
          },
        ],
      },
      {
        id: 'about',
        title: 'About this server',
        settings: [
          {
            id: 'managed-server',
            adminOnly: true,
            onManaged: 'only',
            title: 'Updates',
            description: 'This server is updated and restarted by whoever runs it, not from here.',
            words: 'upgrade version release reboot install ai software runtime yt-dlp storage move data folder docker container',
          },
          {
            id: 'about-status',
            title: 'Installed parts',
            description: 'Useful when something does not work or you ask for help.',
            words: 'version runtime diagnostics ffmpeg ffprobe native host brave chrome tools packaged',
          },
          {
            id: 'background-failures',
            adminOnly: true,
            title: 'Failed in the background',
            description: 'Work the server did by itself, and everyone’s tagging jobs and uploads, that went wrong lately.',
            words: 'error errors problem diagnostics log trouble broken jobs',
          },
          {
            id: 'about-folders',
            adminOnly: true,
            title: 'Folders in use',
            description: 'Where this server keeps its files.',
            words: 'directory path location database posts thumbnails uploads config logs models',
          },
        ],
      },
    ],
  },
]

export const SCOPE_LABELS = {
  account: 'Only your account',
  browser: 'Only this browser',
  server: 'Everyone on this server',
}

export const SAVES_LABELS = {
  now: 'Changes save at once.',
  button: 'Press Save to keep changes.',
  bar: 'Press Save AI settings to keep changes.',
}

const sections = new Map()
const settings = new Map()
for (const group of SETTINGS_GROUPS) {
  for (const section of group.sections) {
    sections.set(section.id, { ...section, group })
    for (const setting of section.settings) {
      settings.set(setting.id, {
        ...setting,
        section,
        group,
        adminOnly: section.adminOnly === true || setting.adminOnly === true,
        onManaged: section.onManaged || setting.onManaged,
      })
    }
  }
}

export const allSettings = [...settings.values()]

// Whether a section or setting is there at all, for this account on this server.
export function isOffered({ adminOnly, onManaged }, { isAdmin, managed }) {
  if (adminOnly && !isAdmin) return false
  return managed ? onManaged !== 'gone' : onManaged !== 'only'
}

// A group with nothing in it for this account is not shown at all.
export function groupsFor(account) {
  return SETTINGS_GROUPS.filter((group) => allSettings.some((setting) => setting.group.id === group.id && isOffered(setting, account)))
}

export function findSection(id) {
  if (!sections.has(id)) throw new Error(`Settings section "${id}" is not in settingsIndex.js`)
  return sections.get(id)
}

export function findSetting(id) {
  if (!settings.has(id)) throw new Error(`Setting "${id}" is not in settingsIndex.js, so search could not find it`)
  return settings.get(id)
}
