.. _ansible_collections.benemon.nomad.docsite.exec:

Running tasks inside allocations
================================

:ansplugin:`benemon.nomad.nomad_exec#connection` runs a play's tasks inside a
task of a running allocation, over the
`allocation exec API <https://developer.hashicorp.com/nomad/api-docs/allocations#exec-allocation>`_
that ``nomad alloc exec`` uses. Each command travels through the Nomad server
to the client node and into the task.

Prerequisites
-------------

- nomadpy with its ``exec`` extra, which installs the ``websockets`` package:

  .. code-block:: console

     pip install 'nomadpy[exec]'

- A token whose ACL policy grants ``alloc-exec`` on the allocation's
  namespace. Tasks on the ``raw_exec`` driver need ``alloc-node-exec`` as
  well. Nomad's `ACL policy reference <https://developer.hashicorp.com/nomad/docs/other-specifications/acl-policy#namespace-rules>`_
  defines both capabilities.

.. note::

   Commands run as the task's user. ``become`` is not supported.

.. warning::

   Modules can fail to run in tasks on the podman driver. A module's payload
   reaches the interpreter over stdin, and so does a file sent to ``cat``, so
   modules need the exec session to deliver the end of stdin. With Nomad
   Enterprise 2.0.4 and Podman 5.8.2, an exec session into a podman task
   delivers the data but never its end
   (`issue 17 <https://github.com/benemon/ansible-collection-nomad/issues/17>`_).
   A module there waits until ``ansible_nomad_exec_timeout`` runs out. When
   the timeout is unset, it waits indefinitely. Only ``raw`` works in such a
   task. Turning pipelining off does not help, because files travel over
   stdin too. Other versions are not tested.

Hosts
-----

A host is one allocation and one task in it. Two variables name them:

.. list-table::
   :header-rows: 1

   * - Variable
     - Meaning
   * - ``ansible_nomad_alloc_id``
     - the allocation ID, in full
   * - ``ansible_nomad_task``
     - the task to run in
   * - ``ansible_nomad_namespace``
     - the allocation's namespace; falls back to :ansenvvar:`NOMAD_NAMESPACE`

The connection options are the same as everywhere else in the collection,
as ``ansible_nomad_address``, ``ansible_nomad_token`` and so on, with the
same environment fallbacks; see
:ref:`ansible_collections.benemon.nomad.docsite.reference`.

The :ansplugin:`benemon.nomad.nomad#inventory` inventory plugin sets the
allocation ID and namespace on every allocation host, so a play over its
hosts needs only the connection and the task name:

.. code-block:: yaml

   # allocations.nomad.yml
   plugin: benemon.nomad.nomad
   clients: false
   allocations: true

.. code-block:: yaml

   - hosts: nomad_job_web
     connection: benemon.nomad.nomad_exec
     vars:
       ansible_nomad_task: web
     tasks:
       - ansible.builtin.command: cat /etc/hostname

An inventory whose groups each run one task can compose the name instead:

.. code-block:: yaml

   compose:
     ansible_nomad_task: nomad_allocation.TaskStates | first

What the task needs
-------------------

Commands run through the shell ``ansible_shell_executable`` names,
``/bin/sh`` by default. Files go in and out over the same channel, as
``cat`` reading its stdin or writing its stdout, so the task image needs a
POSIX shell and ``cat``. Modules need Python in the task, found through
``ansible_python_interpreter`` as on any host; raw commands and ``raw`` do
not.

``ansible_nomad_exec_timeout`` bounds, in seconds, the wait for the exec
connection to open and for each frame of output. Unset, a wait has no bound.

Acting on an allocation from outside
------------------------------------

:ansplugin:`benemon.nomad.nomad_allocation#module` restarts, signals or stops
an allocation over the API. :ansplugin:`benemon.nomad.nomad_allocation_info#module`
reads allocations by ID, job or node, and returns a task's stdout or stderr.

.. code-block:: yaml

   - name: The job's allocations
     benemon.nomad.nomad_allocation_info:
       job: web
     register: web

   - name: Reload the web task of each one
     benemon.nomad.nomad_allocation:
       alloc_id: "{{ item.ID }}"
       task: web
       signal: SIGHUP
     loop: "{{ web.allocations }}"
     loop_control:
       label: "{{ item.Name }}"

A restart and a signal always act and always report a change. A stop acts on
an allocation whose client status is not yet ``complete``, ``failed`` or
``lost``, and reports no change otherwise. By default a stop waits for the
allocation to reach one of those statuses.
