// 개별 경로도 비공개 서버에서 계산합니다.
window.HousingRoutes = {
  async getRoute(start, end, mode, key, limits = {}) {
    const response = await fetch('/api/route', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ start, end, mode, limits }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || '경로 조회 실패');
    return data.route;
  }
};
