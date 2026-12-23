// The settings under "Search and tags"; settingsIndex.js explains the fields.
export const search = {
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
          description: 'Let every account search Danbooru, Gelbooru, Safebooru, e621, Sankaku and other people’s NekoBoorus, and import posts from them.',
          more: 'Searches for Danbooru, e621 and Sankaku go straight from each person’s browser to the site. Gelbooru and Safebooru searches go through this server. Gelbooru also needs the API credentials below. While this is off, nobody sees the source picker.',
          words: 'danbooru gelbooru safebooru e621 sankaku nekobooru invite import remote sites source picker online',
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
}
