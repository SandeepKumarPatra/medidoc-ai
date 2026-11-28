import React, { useState } from 'react';
import { Menu } from 'lucide-react';
import Sidebar from './components/Sidebar';
import Overview from './screens/Overview';
import Evaluation from './screens/Evaluation';
import PolicyQA from './screens/PolicyQA';
import DocumentExtraction from './screens/DocumentExtraction';
import VoiceDesk from './screens/VoiceDesk';

export default function App() {
  const [activeScreen, setActiveScreen] = useState('overview');
  // Only used below 768px: the sidebar is hidden and opened from the top bar.
  const [menuOpen, setMenuOpen] = useState(false);

  const selectScreen = (id) => {
    setActiveScreen(id);
    setMenuOpen(false);
  };

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-slate-50 text-slate-800">
      {/* App Sidebar Shell */}
      <Sidebar activeScreen={activeScreen} onSelectScreen={selectScreen} open={menuOpen} />

      {/* Backdrop behind the open sidebar (small screens only) */}
      {menuOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/50 md:hidden"
          onClick={() => setMenuOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Dynamic Screen View */}
      <div className="flex-1 flex flex-col min-w-0 h-screen overflow-hidden">
        {/* Top bar with menu button (small screens only) */}
        <div className="md:hidden flex items-center space-x-3 px-4 h-14 shrink-0 bg-slate-900 text-white">
          <button
            onClick={() => setMenuOpen(true)}
            className="p-2 -ml-2 rounded-lg hover:bg-slate-800"
            aria-label="Open menu"
          >
            <Menu className="w-5 h-5" />
          </button>
          <span className="font-bold tracking-tight">MediDoc AI</span>
        </div>

        {activeScreen === 'overview' && <Overview />}
        {activeScreen === 'eval' && <Evaluation />}
        {activeScreen === 'qa' && <PolicyQA />}
        {activeScreen === 'extract' && <DocumentExtraction />}
        {activeScreen === 'voice' && <VoiceDesk />}
      </div>
    </div>
  );
}
