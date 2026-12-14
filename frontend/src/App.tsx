import {
  Navigate,
  Outlet,
  Route,
  RouterProvider,
  createBrowserRouter,
  createRoutesFromElements,
} from 'react-router-dom'
import { AppShell } from './layout/AppShell'
import { ProjectScope } from './layout/ProjectScope'
import { DialogHost } from './components/DialogHost'
import { ToastHost } from './components/ToastHost'
import { LegacyProjectRedirect } from './components/LegacyProjectRedirect'
import { AuthPage } from './pages/AuthPage'
import { ProjectsPage } from './pages/ProjectsPage'
import { LibraryPage } from './pages/LibraryPage'
import { ExtractFramesPage } from './pages/ExtractFramesPage'
import { AssetSearchPage } from './pages/AssetSearchPage'
import { ClassesPage } from './pages/ClassesPage'
import { TagsPage } from './pages/TagsPage'
import { DatasetsPage } from './pages/DatasetsPage'
import { AnnotatePage } from './pages/AnnotatePage'
import { VideoClassifyPage } from './pages/VideoClassifyPage'
import { VersionsPage } from './pages/VersionsPage'
import { PublishVersionPage } from './pages/PublishVersionPage'
import { VersionDetailPage } from './pages/VersionDetailPage'
import { ModelsPage } from './pages/ModelsPage'
import { InferListPage } from './pages/InferListPage'
import { InferNewPage } from './pages/InferNewPage'
import { InferDetailPage } from './pages/InferDetailPage'
import { JobsPage } from './pages/JobsPage'
import { TodosPage } from './pages/TodosPage'
import { AccountPage } from './pages/AccountPage'
import {
  AdminShell,
  AssetsPanel,
  AssistModelsPanel,
  ConfigPanel,
  JobsPanel,
  SystemEventsPanel,
  UsersPanel,
} from './admin'
import { useAppStore } from './store/appStore'
import { projectPath } from './lib/projectRoutes'
import './styles/tokens.css'
import './styles/base.css'
import './styles/components.css'

function HomeRedirect() {
  const projectId = useAppStore((s) => s.projectId)
  return (
    <Navigate
      to={projectId ? projectPath(projectId, '/library') : '/projects'}
      replace
    />
  )
}

const LEGACY_PREFIXES = [
  'library',
  'extract-frames',
  'assets',
  'classes',
  'tags',
  'datasets',
  'annotate',
  'versions',
  'models',
  'infer',
  'jobs',
  'todos',
] as const

function RootLayout() {
  return <Outlet />
}

const router = createBrowserRouter(
  createRoutesFromElements(
    <Route element={<RootLayout />}>
      <Route path="/login" element={<AuthPage />} />
      <Route path="/admin" element={<AdminShell />}>
        <Route index element={<Navigate to="users" replace />} />
        <Route path="users" element={<UsersPanel />} />
        <Route path="assets" element={<AssetsPanel />} />
        <Route path="assist-models" element={<AssistModelsPanel />} />
        <Route path="jobs" element={<JobsPanel />} />
        <Route path="system-events" element={<SystemEventsPanel />} />
        <Route
          path="config"
          element={<Navigate to="/admin/config/account" replace />}
        />
        <Route
          path="config/account"
          element={<ConfigPanel sectionId="account" />}
        />
        <Route
          path="config/ingest"
          element={<ConfigPanel sectionId="ingest" />}
        />
        <Route
          path="config/assist"
          element={<ConfigPanel sectionId="assist" />}
        />
        <Route
          path="config/jobs"
          element={<ConfigPanel sectionId="jobs" />}
        />
        <Route
          path="config/storage"
          element={<ConfigPanel sectionId="storage" />}
        />
        <Route path="*" element={<Navigate to="users" replace />} />
      </Route>
      <Route element={<AppShell />}>
        <Route index element={<HomeRedirect />} />
        <Route path="projects" element={<ProjectsPage />} />
        <Route path="account" element={<AccountPage />} />
        <Route path="p/:projectId" element={<ProjectScope />}>
          <Route index element={<Navigate to="library" replace />} />
          <Route path="library" element={<LibraryPage />} />
          <Route path="extract-frames" element={<ExtractFramesPage />} />
          <Route path="assets" element={<AssetSearchPage />} />
          <Route path="classes" element={<ClassesPage />} />
          <Route path="tags" element={<TagsPage />} />
          <Route path="datasets" element={<DatasetsPage />} />
          <Route path="todos" element={<TodosPage />} />
          <Route path="annotate/video" element={<VideoClassifyPage />} />
          <Route path="annotate" element={<AnnotatePage />} />
          <Route path="versions/publish" element={<PublishVersionPage />} />
          <Route path="versions/:versionId" element={<VersionDetailPage />} />
          <Route path="versions" element={<VersionsPage />} />
          <Route path="models" element={<ModelsPage />} />
          <Route path="infer/new" element={<InferNewPage />} />
          <Route path="infer/:runId" element={<InferDetailPage />} />
          <Route path="infer" element={<InferListPage />} />
          <Route path="jobs" element={<JobsPage />} />
          <Route path="*" element={<Navigate to="library" replace />} />
        </Route>
        {LEGACY_PREFIXES.map((prefix) => (
          <Route
            key={prefix}
            path={`${prefix}/*`}
            element={<LegacyProjectRedirect />}
          />
        ))}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Route>,
  ),
)

export default function App() {
  return (
    <>
      <RouterProvider router={router} />
      <DialogHost />
      <ToastHost />
    </>
  )
}
