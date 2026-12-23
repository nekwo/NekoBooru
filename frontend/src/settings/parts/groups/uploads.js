// The settings under "Uploads"; settingsIndex.js explains the fields.
export const uploads = {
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
          more: 'Export the file from your browser with an extension such as “Get cookies.txt LOCALLY”, then upload it here. It works like your login for that site, so it stays on this server and is used only for downloads that an admin starts, unless you allow more below.',
          words: 'cookie login sign in password yt-dlp youtube twitter nsfw age restricted private session',
        },
        {
          id: 'cookies-for-everyone',
          title: 'Use them for every account’s downloads',
          description: 'Off, only admins’ downloads use the cookies. On, every account here that may download links can save whatever your login can see there, also private or paid videos.',
          more: 'The accounts never get the cookies themselves, but the site sees every download as yours. Deleting the cookies file turns this off.',
          words: 'cookie login share all users accounts members private paid yt-dlp',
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
          words: 'yt-dlp ytdlp update upgrade install latest python path broken download fails youtube javascript deno node',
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
}
