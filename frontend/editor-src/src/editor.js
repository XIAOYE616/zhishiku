import { Editor, Extension } from '@tiptap/core'
import StarterKit from '@tiptap/starter-kit'
import TaskList from '@tiptap/extension-task-list'
import TaskItem from '@tiptap/extension-task-item'
import Placeholder from '@tiptap/extension-placeholder'
import { Plugin } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'
import { Fragment, Slice } from '@tiptap/pm/model'

const blockTypes = ['paragraph','heading','bulletList','orderedList','listItem','taskList','taskItem','blockquote','codeBlock','horizontalRule']
const newId = () => crypto.randomUUID()
const StableIds = Extension.create({
  name: 'stableBlockIds',
  addGlobalAttributes() {
    return [{ types: blockTypes, attributes: { blockId: {
      default: null, parseHTML: element => element.getAttribute('data-block-id'),
      renderHTML: attributes => attributes.blockId ? { 'data-block-id': attributes.blockId } : {},
    } } }]
  },
  addProseMirrorPlugins() {
    return [new Plugin({
      state: {
        init: () => null,
        apply: (tr, previous) => tr.getMeta('noteHighlight') !== undefined ? tr.getMeta('noteHighlight') : previous,
      },
      appendTransaction(transactions, oldState, state) {
        if (!transactions.some(t => t.docChanged)) return null
        const seen = new Set(), tr = state.tr
        state.doc.descendants((node, pos) => {
          if (!blockTypes.includes(node.type.name)) return
          let id = node.attrs.blockId
          if (!id || seen.has(id)) { id = newId(); tr.setNodeMarkup(pos, undefined, { ...node.attrs, blockId: id }) }
          seen.add(id)
        })
        return tr.docChanged ? tr : null
      },
      props: {
        decorations(state) {
          const id = this.getState(state)
          if (!id) return null
          const decorations = []
          state.doc.descendants((node,pos) => {
            if (node.attrs.blockId === id) decorations.push(Decoration.node(pos,pos+node.nodeSize,{class:'block-highlight'}))
          })
          return DecorationSet.create(state.doc,decorations)
        },
        transformPasted(slice) {
          const fresh = fragment => Fragment.fromArray(Array.from({ length: fragment.childCount }, (_, i) => {
            const node = fragment.child(i)
            if (node.isText) return node
            return node.type.create(blockTypes.includes(node.type.name) ? { ...node.attrs, blockId: newId() } : node.attrs, fresh(node.content), node.marks)
          }))
          return new Slice(fresh(slice.content), slice.openStart, slice.openEnd)
        },
      },
    })]
  },
})

export function createNoteEditor(element, onChange, onSelection) {
  const editor = new Editor({
    element,
    extensions: [StarterKit.configure({ heading: { levels: [1,2,3] }, link: { openOnClick: false } }), TaskList, TaskItem.configure({ nested: true }), StableIds, Placeholder.configure({ placeholder: '输入内容，或按 / 插入内容块…' })],
    content: { type: 'doc', content: [{ type: 'paragraph', attrs: { blockId: newId() } }] },
    editorProps: { attributes: { class: 'note-prose', 'aria-label': '笔记正文', spellcheck: 'false' } },
    onUpdate: () => onChange(editor.getJSON()),
    onSelectionUpdate: () => onSelection?.(editor),
  })
  // Assign IDs to any initial document that predates stable IDs.
  editor.view.dispatch(editor.state.tr.setMeta('initialIds', true))
  return editor
}

export function moveBlock(editor, direction) {
  const { state } = editor, $from = state.selection.$from
  if (!$from.depth) return
  const index = $from.index(0), nodes = []
  state.doc.forEach(n => nodes.push(n))
  const target = index + direction
  if (target < 0 || target >= nodes.length) return
  ;[nodes[index], nodes[target]] = [nodes[target], nodes[index]]
  editor.commands.setContent({ type: 'doc', content: nodes.map(n => n.toJSON()) })
  let pos = 0
  for (let i = 0; i < target; i++) pos += nodes[i].nodeSize
  editor.commands.focus(pos + 1)
}

export function reorderBlock(editor, from, to) {
  const nodes = editor.getJSON().content || []
  if (from < 0 || from >= nodes.length || to < 0 || to >= nodes.length || from === to) return
  const [node] = nodes.splice(from, 1)
  nodes.splice(to, 0, node)
  editor.commands.setContent({ type: 'doc', content: nodes })
}
