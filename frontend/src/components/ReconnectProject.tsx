export default function ReconnectProject({ name, pending, onConfirm, onNewChat, onCancel }: {
  name: string; pending: boolean; onConfirm: () => void; onNewChat: () => void; onCancel: () => void
}) {
  return <div className="preview-notice" role="group" aria-label="Reconnect project">
    <p>Reconnect this chat to <strong>{name}</strong>? Your messages will be kept.</p>
    <button type="button" className="text-button" disabled={pending} onClick={onConfirm}>Reconnect this chat</button>{' '}
    <button type="button" className="text-button" disabled={pending} onClick={onNewChat}>Start a new chat</button>{' '}
    <button type="button" className="text-button" disabled={pending} onClick={onCancel}>Cancel</button>
  </div>
}
