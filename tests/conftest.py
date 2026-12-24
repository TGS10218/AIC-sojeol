"""앱을 불러오는 테스트가 사용자의 실제 저장 파일(data/sojeol.db)을 열지 않게 함."""
import os
import tempfile

os.environ["SOJEOL_DB"] = os.path.join(tempfile.mkdtemp(prefix="sojeol-test-"), "test.db")
