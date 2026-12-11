chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "draft-reply",
    title: "Draft a reply",
    contexts: ["selection"]
  });
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
});

// Fallback when the page layout changes and Scan finds nothing:
// select the post text, right-click, Draft a reply.
chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== "draft-reply") return;
  chrome.sidePanel.open({ windowId: tab.windowId });
  chrome.storage.session.set({ incoming: info.selectionText, at: Date.now() });
});
