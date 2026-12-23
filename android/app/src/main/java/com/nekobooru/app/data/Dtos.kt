package com.nekobooru.app.data

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

/** Mirrors the backend's Post.to_dict() (see backend/app/models/post.py). */
@Serializable
data class PostDto(
    val id: Int,
    val sha256: String,
    /** Null while the server does not know it, or is from before it told; "" when it cannot read the file. */
    val md5: String? = null,
    val filename: String? = null,
    val originalName: String? = null,
    val extension: String? = null,
    val fileSize: Long = 0,
    val width: Int? = null,
    val height: Int? = null,
    val duration: Double? = null,
    val safety: String = "safe",
    val source: String? = null,
    val createdAt: String? = null,
    val updatedAt: String? = null,
    val deletedAt: String? = null,
    val tags: List<String> = emptyList(),
    val isFavorited: Boolean = false,
    val contentUrl: String = "",
    val thumbUrl: String = "",
    // Whose it is: nobody else's and not in the server library for one's own. Older servers do not say.
    val sharedBy: String? = null,
    val inServerLibrary: Boolean? = null,
) {
    val isVideo: Boolean
        get() = extension == ".mp4" || extension == ".webm"
}

@Serializable
data class PostListResponse(
    val results: List<PostDto> = emptyList(),
    val total: Int = 0,
    val page: Int = 1,
    val limit: Int = 42,
    val pages: Int = 0,
)

/** Mirrors CreatePostRequest (backend/app/library/routes/posts.py). No defaults: those would not be sent. */
@Serializable
data class NewPostDto(
    val contentToken: String,
    val tags: List<String>,
    val safety: String,
    val source: String?,
    /** "mine" is refused where everyone shares what they add; null leaves it to the server. */
    val library: String?,
    val autoTag: Boolean,
    /** We can wait for a job, which a large file is saved by; an older server saves it right away. */
    val mayAnswerLater: Boolean,
)

/** What POST /api/posts answers: a post, of which nothing is needed, or the job that makes it. */
@Serializable
data class CreatedPostDto(val job: UploadJobDto? = null)

/** ``error`` is what the request would have been refused with. */
@Serializable
data class UploadJobDto(
    val id: String,
    val status: String,
    val overallProgress: Double = 0.0,
    val message: String? = null,
    val error: JsonObject? = null,
)

@Serializable
data class PostTagsDto(val tags: List<String>)

@Serializable
data class HealthDto(
    val status: String = "",
    val service: String = "",
)

/** Mirrors backend TokenLoginRequest (app/accounts/router.py POST /api/auth/token-login). */
@Serializable
data class TokenLoginRequestDto(
    val username: String,
    val password: String,
    /** No default: one is left out of the request, and the server puts its own. */
    val label: String,
)

/** Mirrors User.to_dict() plus the one-time raw token minted by that endpoint. */
@Serializable
data class TokenLoginResponseDto(
    val id: Int = 0,
    val username: String = "",
    val isAdmin: Boolean = false,
    val isActive: Boolean = true,
    val token: String = "",
)

/** Who the token belongs to. */
@Serializable
data class MeDto(val id: Int, val username: String, val serverLibrary: ServerLibraryDto? = null)

/** The library that everyone on the server sees. ``mustAdd``: all that this account adds goes there. */
@Serializable
data class ServerLibraryDto(val mustAdd: Boolean = false)

/** ``publicKey`` is the server's own, whatever its address; null when it has none. */
@Serializable
data class ServerDto(val publicKey: String? = null)
