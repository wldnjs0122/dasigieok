# 다시기억 (개인용 MVP)

수업 녹음과 판서 사진을 넣어두면, 나중에 "과제 마감 언제라고 했지?"처럼 물어봐서
**그 말을 한 지점부터 다시 듣고, 그때 찍은 판서까지** 같이 볼 수 있는 도구.
전부 맥북 안에서 돌아가고 비용 0원.

## 처음 한 번만: 설치

```bash
cd ~/dasigieok
python3 -m venv .venv               # 이 프로젝트 전용 파이썬 환경
source .venv/bin/activate
pip install -r requirements.txt     # 몇 분 걸림
```

그리고 `timetable.json`을 열어서 **실제 시간표로 고치기** (지금은 예시).
시간표가 맞으면 녹음 시각만 보고 과목을 알아서 붙여줌.

## 매일 쓰는 법

터미널을 새로 열 때마다 먼저:
```bash
cd ~/dasigieok && source .venv/bin/activate
```

1. **수업 때**: 아이폰 음성 메모로 녹음, 판서는 카메라로 찍기
2. **수업 끝나고**: 녹음과 사진을 맥으로 에어드롭 → `inbox` 폴더에 넣기
3. **처리**: `python inbox.py`
   - 녹음은 받아쓰기 + 검색 색인, 사진은 찍은 시각으로 강의·지점에 자동 연결 + 글자 인식
   - 처리한 파일은 `archive` 폴더로 옮겨짐
   - 처음엔 모델 다운로드 때문에 오래 걸림 (받아쓰기 1.6GB, 검색 0.5GB). 두 번째부터 빠름
4. **찾기**
   - 터미널: `python search.py 과제 마감 언제야`
   - 화면(맥): `python app.py` → 브라우저에서 http://localhost:8000
   - 화면(아이폰): `python app.py --phone` → 출력된 주소를 아이폰 사파리에서 열기
     (공유 → 홈 화면에 추가 하면 앱처럼 쓸 수 있음. 집 와이파이에서만 쓰기 추천)

## 완전 자동으로 쓰기 (추천)

1. 아이폰: [SHORTCUTS.md](SHORTCUTS.md) 보고 단축어 설정 → 수업 시간에 자동 녹음 → iCloud에 올라감
2. 맥: 한 번만 실행
   ```bash
   ./auto.sh on
   ```
   → 맥이 켜져 있는 동안 15분마다 inbox와 iCloud 폴더를 확인해서 알아서 처리, 끝나면 알림
   - 기록 보기 `./auto.sh log` · 지금 바로 실행 `./auto.sh now` · 끄기 `./auto.sh off`
   - 맥 뚜껑이 닫혀 있으면 안 돌고, 다음에 열었을 때 밀린 걸 처리함

## 파일 구조

| 파일 | 하는 일 |
|---|---|
| `inbox.py` | inbox 폴더 + iCloud 폴더 한 번에 처리 (보통 이것만 실행) |
| `auto.sh` | 15분마다 자동 처리 켜기/끄기 |
| `SHORTCUTS.md` | 아이폰 자동 녹음 단축어 설정법 |
| `transcribe.py` | 녹음 → 받아쓰기 (Whisper) |
| `index.py` | 받아쓴 문장을 30초씩 묶어 의미 검색 색인 |
| `photos.py` | 사진 → 촬영 시각으로 강의 연결 + 글자 인식 |
| `search.py` | 의미 검색 + 키워드 보너스 |
| `app.py`, `static/index.html` | 웹 화면 |
| `embed.py` | 문장 → 임베딩 벡터 |
| `timetable.py`, `timetable.json` | 시간표로 과목 자동 판별 |
| `db.py` | SQLite 저장소 (`data/memory.db` 파일 하나) |

## 문제 생기면
- 메모리 부족으로 받아쓰기가 죽으면: `python transcribe.py 파일 --model mlx-community/whisper-small-mlx`
- 과목이 "기타"로 붙으면: `timetable.json` 시간 확인
- 자동 실행이 iCloud 폴더를 못 읽으면 (`./auto.sh log`에 Operation not permitted):
  시스템 설정 → 개인정보 보호 및 보안 → 전체 디스크 접근 권한 → `+` → `~/dasigieok/.venv/bin/python3` 추가
- 검색 결과가 너무 많거나 적으면: `search.py`의 `CUTOFF` 값 조절 (크게 = 더 많이)

## 진행 단계
- [x] 1단계: 녹음 → 타임스탬프 텍스트
- [x] 2단계: 의미 검색 (단어가 달라도 뜻으로 찾기)
- [x] 3단계: 판서 사진 연결 + 글자 인식
- [x] 웹 화면 (아이폰 접속, 찾은 지점부터 재생)
- [ ] 4단계: 자연어 답변 + 근거
- [x] 5단계: 아이폰 단축어로 수업 시간 자동 녹음 + 맥 자동 처리
