# 설계

- 목적: 추측과 검증된 지식을 분리 저장하고, 출처·모순·비용·되돌리기를 추적한다(SKILL 규칙 6).
- 상태: conjecture → verified(검증기 이름 필수, 부모 모두 verified) / rejected. verified → retracted(철회).
  철회 시 그 주장에서 파생된 verified 주장은 conjecture로 강등(demote).
- 되돌리기: admit에 update(예: 모델 가중치 변화량)를 실어 두면 retract/rollback이 이를 돌려준다. 호출자가 빼면 원상복구.
- 로그: propose/admit/reject/retract/demote 이벤트를 추가만 한다. 로그만으로 상태 재현(replay_state).
- 관계: supports, contradicts, refines, derives, precedes. tbg로는 precedes만 내보낸다(tbg 엣지 의미가 시간 순서이므로).
- 모순: 단일 답 질의에 서로 다른 verified 답 둘 이상(functional), 또는 contradicts 관계로 이어진 verified 둘(explicit).
- 경계: 소수 가설 보존·앙상블 집계는 duens, 수용 판정(게이트)은 epistemic-gate.
