import random
from dataclasses import dataclass


@dataclass(eq=False)  # 같은 곡을 두 번 넣어도 서로 다른 항목으로 취급한다.
class Track:
    title: str
    url: str
    stream_url: str | None = None  # 시간이 지나면 만료되므로 재생 직전에 확인한다.
    stream_fetched_at: float = 0.0
    stream_available_at: float = 0.0  # 이 시각(Unix 시간) 전에는 YouTube 가 403 으로 거부한다.


class TrackQueue:
    """재생 순서만 관리한다. Discord 나 yt-dlp 에는 의존하지 않는다."""

    def __init__(self):
        self.tracks: list[Track] = []
        self.index = 0
        self.repeat = False

    def __len__(self) -> int:
        return len(self.tracks)

    @property
    def current(self) -> Track | None:
        return self.tracks[self.index] if self.index < len(self.tracks) else None

    @property
    def has_next(self) -> bool:
        return self.index + 1 < len(self.tracks)

    def add(self, track: Track):
        self.tracks.append(track)

    def advance(self):
        """곡이 끝까지 재생됐을 때 호출한다. 반복 모드면 같은 곡에 머문다."""
        if not self.repeat:
            self.skip()

    def skip(self):
        """반복 모드와 관계없이 다음 곡으로 넘어간다."""
        self.index += 1

    def previous(self) -> bool:
        if self.index == 0:
            return False
        self.index -= 1
        return True

    def shuffle(self):
        """현재 곡과 이미 재생한 곡은 두고, 남은 곡만 섞는다."""
        upcoming = self.tracks[self.index + 1:]
        random.shuffle(upcoming)
        self.tracks[self.index + 1:] = upcoming

    def remove(self, position: int) -> Track:
        """현재 곡을 삭제하면 바로 뒤의 곡이 현재 곡이 된다."""
        track = self.tracks.pop(position)
        if position < self.index:
            self.index -= 1
        return track

    def move(self, position: int, new_position: int) -> Track:
        """곡을 옮긴다. 현재 곡은 위치가 바뀌어도 그대로 현재 곡이다."""
        current = self.current
        track = self.tracks.pop(position)
        self.tracks.insert(new_position, track)
        if current is not None:
            self.index = self.tracks.index(current)
        return track

    def clear(self):
        self.tracks.clear()
        self.index = 0
        self.repeat = False
