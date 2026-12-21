# 다시기억 (개인용 MVP)

> 🇺🇸 [English README](README.en.md): 설계 이유, 구조도, 해결한 문제 정리 (포트폴리오용)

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

## 멀티모달: 판서 그림 이해 + 근거 붙은 AI 답변 (선택)

이미지와 글을 같이 이해하는 작은 AI(Qwen3-VL-2B, 4비트)를 맥북 안에서 돌려서 두 가지를 해줌.

1. **판서 그림 이해**: 사진마다 "이진 탐색 트리 삭제 과정 그림, 루트 8..." 같은 설명을 써서 검색에 넣음.
   글자만 읽던 예전과 달리 그림·도표·화살표·수식으로도 찾을 수 있음.
2. **근거 붙은 답변**: "과제 마감 언제야?" → 찾은 녹음 구간과 그때 찍은 판서 사진을 AI가 같이 보고
   "기말 레포트는 다음 주 금요일(12/18) 자정까지예요 [1]"처럼 답함. 번호를 누르면 그 지점부터 다시 들음.

설치 (처음 한 번만):
```bash
pip install -r requirements-ai.txt
caffeinate -d &            # 다운로드 동안 맥이 잠들지 않게
python vlm.py --download   # 모델 약 1.8GB. 느린 와이파이면 오래 걸림. 끊겨도 다시 치면 이어 받음
python vlm.py              # "✅ 사용 가능"이 나오면 끝
```

쓰는 법:
- `python inbox.py`가 녹음·사진 처리 후 판서 사진 이해까지 알아서 함 (모델이 있을 때만, 없으면 건너뜀)
- 이미 넣어둔 사진도 한 번에: `python vision.py`
- 터미널에서 물어보기: `python ask.py 과제 마감 언제야`
- 웹 화면: 검색 결과 맨 위 **🤖 AI 답변 받기** 버튼
- 사진 한 장 시험: `python vlm.py --test archive/판서.jpg`

참고:
- 모델이 없어도 기존 기능(받아쓰기·검색·판서 글자 인식)은 전부 그대로 돌아감
- 8GB 맥북 기준: 사진 한 장 설명에 수십 초, 답변 하나에 10~30초. 첫 답변은 모델 불러오느라 더 걸림
- 메모리 때문에 받아쓰기가 끝난 다음 별도 프로세스로 사진 이해를 돌림
- 품질을 더 원하면 4B 모델(약 3.1GB): `export DASI_VLM_MODEL=mlx-community/Qwen3-VL-4B-Instruct-4bit`
  (바꾼 뒤 `python vlm.py --download`, 이미 설명한 사진은 `python vision.py --redo`)
- "다음 주 금요일" 같은 날짜는 작은 AI가 자주 틀려서, 녹음 날짜 기준으로 코드가 미리 계산해서 넘겨줌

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

## 성능 평가 (내 강의로 숫자 뽑기)

설정을 바꿨을 때 정말 좋아졌는지 감 말고 숫자로 확인하는 용도. 평가 파일은 수업 내용이라 `data/eval/`에 저장됨 (깃에 안 올라감).

```bash
python eval.py init                                   # 질문 파일 틀 + 강의 목록
python eval.py transcript 2026-12-09 자료구조            # 받아쓴 내용을 시간과 같이 보기
#  → data/eval/questions.json에 질문과 정답 시각 적기 (10~20개 추천)
#    {"q": "과제 마감 언제야", "answers": [{"lecture": "2026-12-09 자료구조", "at": "41:20"}]}
python eval.py ref 2026-12-09 자료구조 --from 10:00 --to 15:00   # (선택) 받아쓰기 정답 파일
#  → Whisper 글이 채워진 파일이 생김. 녹음 들으면서 틀린 곳만 고치기 (5분 분량이면 충분)
python eval.py                                        # 평가 → 표 출력 + data/eval/report_날짜.md
```

- **hit@1/3/5**: 정답 지점이 검색 결과 상위 1/3/5개 안에 든 질문 비율 · **MRR**: 정답 순위의 역수 평균 (둘 다 높을수록 좋음)
- 키워드 보너스를 켰을 때와 껐을 때를 같이 보여줘서, 키워드 보너스가 실제로 도움이 되는지 알 수 있음
- 틀린 질문은 대신 1등으로 나온 구간을 보여줌 → 원인 찾기
- **CER**: 받아쓰기 글자 오류율 (띄어쓰기·문장부호 무시, 낮을수록 좋음). 잘못 알아들은 단어도 보여줌
  → 자주 틀리는 전문용어가 보이면 `transcribe.py`의 `initial_prompt`에 넣어 보기
- 정답 파일을 Whisper 글을 고쳐서 만드는 방식이라, 고칠 때 대충 넘기면 CER이 실제보다 낮게 나옴. 꼼꼼히 듣기

## 테스트 (코드 고친 뒤 확인용)

```bash
pip install pytest
pytest -q        # 몇 초. 가짜 임베딩 + 임시 DB라 진짜 기록은 안 건드림
```
GitHub에 올리면 자동으로도 돌아감 (Actions 탭).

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
| `vlm.py` | 이미지+글 이해 AI 엔진 (모델 받기·상태 확인) |
| `vision.py` | 판서 사진 → AI 설명 → 검색 색인 |
| `ask.py` | 질문 → 근거 모으기 → AI 답변 + 근거 번호 |
| `eval.py` | 검색 정확도(hit@k, MRR) + 받아쓰기 오류율(CER) 평가 |
| `app.py`, `static/index.html` | 웹 화면 |
| `embed.py` | 문장 → 임베딩 벡터 |
| `timetable.py`, `timetable.json` | 시간표로 과목 자동 판별 |
| `db.py` | SQLite 저장소 (`data/memory.db` 파일 하나) |
| `tests/` | 핵심 로직 자동 테스트 (묶기·검색·시간표·날짜 계산·사진 연결·평가) |

## 문제 생기면
- 메모리 부족으로 받아쓰기가 죽으면: `python transcribe.py 파일 --model mlx-community/whisper-small-mlx`
- 과목이 "기타"로 붙으면: `timetable.json` 시간 확인
- 자동 실행이 iCloud 폴더를 못 읽으면 (`./auto.sh log`에 Operation not permitted):
  시스템 설정 → 개인정보 보호 및 보안 → 전체 디스크 접근 권한 → `+` → `~/dasigieok/.venv/bin/python3` 추가
- AI 답변 버튼이 회색이면: `python vlm.py`로 무엇이 빠졌는지 확인
- AI가 "Stream" 관련 에러로 죽으면: `pip install -U mlx mlx-vlm` 후 다시
- 검색 결과가 너무 많거나 적으면: `search.py`의 `CUTOFF` 값 조절 (크게 = 더 많이)

## 진행 단계
- [x] 1단계: 녹음 → 타임스탬프 텍스트
- [x] 2단계: 의미 검색 (단어가 달라도 뜻으로 찾기)
- [x] 3단계: 판서 사진 연결 + 글자 인식
- [x] 웹 화면 (아이폰 접속, 찾은 지점부터 재생)
- [x] 4단계: 자연어 답변 + 근거 (멀티모달: 녹음 + 판서 사진을 같이 보고 답함)
- [x] 판서 그림 이해 (글자뿐 아니라 그림·도표 내용으로 검색)
- [x] 5단계: 아이폰 단축어로 수업 시간 자동 녹음 + 맥 자동 처리
- [x] 평가 도구 (`eval.py`)
- [x] 자동 테스트 + GitHub Actions
- [ ] 실제 강의로 평가 숫자 뽑기 (질문 10~20개 + 받아쓰기 5분 분량)
- [ ] 멀티모달 모델 받고 맥에서 첫 실행
