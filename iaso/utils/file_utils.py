import mimetypes



IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "gif", "bmp", "tiff", "webp"]
VIDEO_EXTENSIONS = ["mp4", "mov"]
DOCUMENT_EXTENSIONS = ["pdf", "doc", "docx", "xls", "xlsx", "csv", "txt"]
AUDIO_EXTENSIONS = ["mp3", "wav", "ogg", "m4a"]


def get_file_type(file):
    if file:
        mime_type, _ = mimetypes.guess_type(file.name)
        return mime_type
    return None
