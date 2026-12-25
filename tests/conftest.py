"""앱을 불러오는 테스트가 사용자의 실제 저장 파일(data/sojeol.db)을 열거나 진짜 Gemma를 부르지 않게 함."""
import os
import tempfile

os.environ["SOJEOL_DB"] = os.path.join(tempfile.mkdtemp(prefix="sojeol-test-"), "test.db")
os.environ["OLLAMA_HOST"] = "http://localhost:9"  # 위기 턴이 취소한 답이 테스트가 끝난 뒤 늦게 돌며 진짜 모델을 불렀음
