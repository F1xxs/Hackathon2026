import { useEffect, useRef } from "react";
import type { ReactNode } from "react";

export function Modal({
  children,
  label,
  onClose,
  wide = false,
}: {
  children: ReactNode;
  label: string;
  onClose: () => void;
  wide?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => node?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className={`modal${wide ? " preview-modal" : ""}`}
      aria-label={label}
      onCancel={onClose}
    >
      {children}
    </dialog>
  );
}
