import Header from '../components/common/Header'
import CareManagement from '../components/care/CareManagement'

export default function ChildSettingsPage() {
  return <main className="px-5 py-6"><Header title="아이 정보와 분석 설정" subtitle="월령과 시간 기록 참고 설정"/><CareManagement mode="settings"/></main>
}
