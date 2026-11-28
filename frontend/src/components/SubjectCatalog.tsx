import { Icon } from '../Icons'
import type { Subject } from '../study-data'
import type { User, ApiSubject } from '../api/types'
import JoinSubjectForm from './JoinSubjectForm'

export default function SubjectCatalog({ subjects, user, csrfToken, error, onCreate, onEdit, onJoined }: {
  subjects: Subject[]; user: User; csrfToken: string; error: string
  onCreate: () => void; onEdit: (subject: Subject) => void; onJoined: (subject: ApiSubject) => void
}) {
  const teacher = user.role === 'teacher'
  return <section className="subject-selection" aria-labelledby="choose-subject-title">
    <div className="subject-selection-heading"><div><h1 id="choose-subject-title">Choose a subject to start a chat</h1>
      <p>{teacher ? 'Manage your subjects and their source materials.' : 'Answers use the materials your teacher has shared for that subject.'}</p>
    </div>{teacher && <button type="button" className="primary-button" onClick={onCreate}><Icon name="plus" />Create subject</button>}</div>
    {error && <p className="chat-error" role="alert">{error}</p>}
    {!subjects.length && <div className="catalog-state"><h2>{teacher ? 'Create your first subject' : 'No subjects yet'}</h2>
      <p>{teacher ? 'Add a subject, then upload the materials students will study.' : 'Enter a join code from your teacher to enroll.'}</p>
    </div>}
    <div className="subject-grid">{subjects.map(subject => <article className={`subject-tile${teacher ? ' is-managed' : ''}`} key={subject.id}>
      <a className="subject-card" href={`#/subject/${subject.id}`} aria-label={`Start a ${subject.title} chat`}>
        <span className="card-icon-row"><span className="card-icon"><Icon name="bookCard" /></span><Icon name="arrowCard" /></span>
        <h2>{subject.title}</h2><p>{subject.description}</p>
      </a>{teacher && <button type="button" className="subject-edit-button" aria-label={`Edit ${subject.title}`} onClick={() => onEdit(subject)}>Edit subject</button>}
    </article>)}</div>
    {!teacher && <JoinSubjectForm csrfToken={csrfToken} onJoined={onJoined} />}
  </section>
}
