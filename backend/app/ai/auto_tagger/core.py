"""The settings a tagging run takes and the result it gives, shared by every part."""
from __future__ import annotations

from dataclasses import dataclass, field

from ...core import normalize_tag


SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
SUPPORTED_VIDEO_EXTS = {".webm", ".mp4"}

DEFAULT_SEMANTIC_PROMPT = (
    "Return compact JSON with keys: tags, safety, rationale, safety_reason, confidence.\n"
    "Use snake_case tags only.\n\n"
    "Semantic description:\n"
    "- The rationale should be a direct factual caption of the visible content. Describe clothing garments, pose, setting, text, and audio/transcript evidence. When describing adult or NSFW visual content, respond plainly with a clear safety classification. If the content is erotic or sexually suggestive, say so plainly and explain why. Do not euphemize visible adult content, but do not invent details that are not visible. If lewd, sketchy, unsafe, or nsfw, explain the concrete visual reason: visible or emphasized body parts, nudity or partial nudity, transparent/tight/revealing garments, lingerie, swimwear, cleavage, underboob, sideboob, pose, framing, explicit acts, and why the safety rating was selected. Do not rely only on suggestive pose. Do not mention sampled frame counts, frame labels, contact sheets, timestamps, or model sampling mechanics.\n\n"
    "Example expected rationale style:\n"
    "\"A single woman with long black hair and brown eyes is shown in a video. She wears a white lace bra and matching panties, revealing her breasts and cleavage. She smiles at the camera while sitting indoors, sometimes touching her head or hair, occasionally resting her hand on her chest or stomach. The setting appears to be an indoor room with soft lighting. Visible details include a mole under her mouth, bare shoulders, and her navel. The content is explicitly erotic due to the revealing lingerie, prominent cleavage, and suggestive poses.\"\n\n"
    "Safety values:\n"
    "- Use safety unsafe for any nudity (exposed breasts, nipples, genitals, or bare buttocks), sexual acts, or other explicit NSFW/adult erotic content; sketchy for suggestive or revealing content without nudity (lingerie, swimwear, cleavage, suggestive poses); and safe for ordinary SFW content. Rate what is visible, not what the existing tags or rating say. safety_reason should briefly explain the classification based only on visible evidence. confidence must be low, medium, or high.\n\n"
    "Tags in priority order:\n"
    "- Return 6-28 useful searchable tags supported by the image, frame, OCR, transcript, or source page.\n"
    "- For video frame collections or contact sheets, compare the sampled frames in order and infer temporal context, but describe it as the video/content, and do not output metadata tags or mention metadata such as frame_1, frame_2, three_frames, timestamps, contact_sheet, or sampled_frame.\n"
    "- When model tag hints are provided, use only their visual tags as grounding. Prefer specific animal type, ear, horn, tail, and clothing hints unless the image clearly contradicts them. Do not output named character, franchise, copyright, or source tags, and do not mention guessed identities in the rationale.\n"
    "- Start with directly visible tags: media type, exact pose/action, subject count, male/female/girl/boy, setting, objects, actions, expression, hair color, eye color, framing, text/audio presence, and meme/edit format.\n"
    "- Always include the main visible pose or action as a searchable tag when clear, such as lying, sitting, standing, kneeling, crouching, squatting, walking, running, jumping, dancing, sleeping, stretching, arms_up, looking_at_viewer, or selfie.\n"
    "- Decompose clothing into specific garments and attributes. Name the garment type separately from pattern or theme. Example cow_print_outfit, bikini, swimsuit, would all be included.\n"
    "- Do not confuse animal ears types or horns for clothing, or horns for ears. Tag what is visibly present, such as animal_ears, cow_horns, white_horns, tail, or cow_tail.\n"
    "- Add frequent or matching primary colors for the scene or clothing, hair color, eye color, standout accessories, exact pose, and anything visually distinctive.\n"
    "- Include screenshot, photo, video, image, or gif when they fit.\n"
    "- If lewd or nsfw explain what is erotic about it with concrete visible evidence, not only pose.\n"
    "- Add semantic/context tags only when supported: political_edit, meme_edit, amv, music_video, captioned, protest, politician, propaganda, music, edit, has_text, text_overlay, has_speech, swastika, sonnenrad, black_sun, national_socialism, hammer_and_sickle, communism."
)

LEGACY_SEMANTIC_PROMPTS = {
    (
        "Return compact JSON only with keys tags, safety, rationale. "
        "Use snake_case tags. Look for higher-level context such as political_edit, meme_edit, amv, music_video, "
        "captioned, protest, politician, propaganda, and contextual edit signals only when visually or transcript supported. "
        "Use national_socialism only for clear Nazi/far-right symbols such as a swastika, sonnenrad, or black_sun. "
        "Use communism only for clear communist symbols such as a hammer_and_sickle or communist red star. "
        "If transcript or audio evidence suggests a song or music-driven edit, include music and edit."
    ),
    "Return JSON semantic tags.",
    # The default before nudity was spelled out as unsafe; saved settings
    # still holding it pick up the current default.
    DEFAULT_SEMANTIC_PROMPT.replace(
        "- Use safety unsafe for any nudity (exposed breasts, nipples, genitals, or bare buttocks), sexual acts, or other explicit NSFW/adult erotic content; sketchy for suggestive or revealing content without nudity (lingerie, swimwear, cleavage, suggestive poses); and safe for ordinary SFW content. Rate what is visible, not what the existing tags or rating say. safety_reason should briefly explain the classification based only on visible evidence. confidence must be low, medium, or high.\n\n",
        "- Use safety safe for ordinary SFW content, sketchy for suggestive/revealing content, and unsafe for explicit NSFW/adult erotic content. safety_reason should briefly explain the classification based only on visible evidence. confidence must be low, medium, or high.\n\n",
    ),
}


@dataclass
class AutoTagOptions:
    enabled: bool = False
    tagNewUploads: bool = False
    tagNewImports: bool = False
    tagImages: bool = True
    tagVideos: bool = True
    wdEnabled: bool = True
    pixaiEnabled: bool = False
    clEnabled: bool = False
    harukaEnabled: bool = False
    harukaLiteEnabled: bool = False
    # On a GPU Haruka Lite calculates in half precision unless this is on.
    harukaLiteFullPrecision: bool = False
    # Ask a public booru for a character's series at tag time. The model's
    # character head is far more reliable than its copyright head, so this fills
    # in copyrights it missed. Off by default: it makes network calls.
    booruLookupEnabled: bool = False
    # Offer tag-name completions from public boorus while typing, for tags this
    # library does not have yet. Off by default: it sends the partial tag you
    # are typing to a third party.
    booruSuggestEnabled: bool = False
    generalThreshold: float = 0.35
    characterThreshold: float = 0.45
    maxTags: int = 40
    addProvenanceTag: bool = True
    provenanceTag: str = "auto_tagged"
    applySafety: bool = True
    unsafeThreshold: float = 0.70
    sketchyThreshold: float = 0.65
    defaultBackfillMode: str = "lightly_tagged"
    lightlyTaggedMaxTags: int = 2
    mergeMode: str = "append_new"
    previewByDefault: bool = True
    videoFrameStrategy: str = "multi"
    videoMaxFrames: int = 4
    # Seconds into the video to analyse, chosen by the user scrubbing the
    # preview. None keeps the automatic sampling. A pinned frame beats any
    # sampling heuristic when the shot that identifies the subject is not where
    # the sampler happens to look.
    videoFrameTime: float | None = None
    qwenVideoUseFps: bool = False
    qwenVideoMaxFrames: int = 20
    videoMaxDurationSeconds: int = 900
    semanticPoliticalEnabled: bool = False
    semanticPrompt: str = DEFAULT_SEMANTIC_PROMPT
    ocrEnabled: bool = False
    whisperEnabled: bool = False
    qwenEnabled: bool = False
    semanticModelId: str = "qwen"
    semanticPromptEnabled: bool = True
    semanticSearchEnabled: bool = False
    saveSemanticAnalysis: bool = False
    characterModelEnabled: bool = False
    torchDevice: str = "auto"
    # Offload inference to a remote GPU worker (another NekoBooru instance with
    # the AI stack installed). When enabled, tag_media() forwards media to the
    # worker's /api/auto-tags/infer instead of running models in this process.
    remoteEnabled: bool = False
    remoteUrl: str = ""
    remoteTimeoutSeconds: int = 120
    excludedTags: list[str] = field(default_factory=list)
    keywordRules: list[dict] = field(default_factory=list)
    inheritSimilarTags: bool = True
    inheritSimilarMaxDistance: int = 4
    inheritSimilarMinTags: int = 1


@dataclass
class AutoTagResult:
    tags: list[str] = field(default_factory=list)
    character_tags: list[str] = field(default_factory=list)
    copyright_tags: list[str] = field(default_factory=list)
    rating: dict[str, float] = field(default_factory=dict)
    safety: str | None = None
    # Whether a verdict that ``safety`` was put together from was unsafe.
    unsafe_seen: bool = False
    categories: dict[str, str] = field(default_factory=dict)
    # normalized tag -> the model's own spelling, e.g.
    # "miyu_blue_archive" -> "miyu (blue archive)". Display only.
    display_names: dict[str, str] = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
    model: str = ""
    enabled: bool = False
    error: str | None = None
    duration_ms: int = 0

    @property
    def all_tags(self) -> list[str]:
        raw = [*self.tags, *self.character_tags, *self.copyright_tags]
        seen: set[str] = set()
        out: list[str] = []
        for tag in raw:
            norm = normalize_tag(tag)
            if norm and norm not in seen:
                seen.add(norm)
                out.append(norm)
        return out
