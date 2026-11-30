.. _ansible_collections.benemon.nomad.docsite.reference:

Connection options and module behaviour
=======================================

Connection options
------------------

Every plugin takes the same connection options. Each one falls back to the
environment variable the `Nomad CLI <https://developer.hashicorp.com/nomad/docs/commands#environment-variables>`_
reads, with the same meaning.

.. list-table::
   :header-rows: 1

   * - Option
     - Environment variable
     - Default
   * - ``address``
     - :ansenvvar:`NOMAD_ADDR`
     - ``http://127.0.0.1:4646``
   * - ``token``
     - :ansenvvar:`NOMAD_TOKEN`
     -
   * - ``namespace``
     - :ansenvvar:`NOMAD_NAMESPACE`
     - ``default``
   * - ``region``
     - :ansenvvar:`NOMAD_REGION`
     - the region of the server answering
   * - ``ca_cert``
     - :ansenvvar:`NOMAD_CACERT`
     -
   * - ``ca_path``
     - :ansenvvar:`NOMAD_CAPATH`
     -
   * - ``client_cert``
     - :ansenvvar:`NOMAD_CLIENT_CERT`
     -
   * - ``client_key``
     - :ansenvvar:`NOMAD_CLIENT_KEY`
     -
   * - ``tls_server_name``
     - :ansenvvar:`NOMAD_TLS_SERVER_NAME`
     -
   * - ``skip_verify``
     - :ansenvvar:`NOMAD_SKIP_VERIFY`
     - ``false``

``namespace`` is present only on plugins whose resource lives in a namespace:
allocations, jobs, variables and volumes. ACL resources, namespaces, node
pools, nodes, quotas and Sentinel policies are cluster-wide. The inventory
plugin's ``namespace`` does not read :ansenvvar:`NOMAD_NAMESPACE` and
defaults to ``*``, every namespace the token can read.

The modules form the ``benemon.nomad.nomad`` action group, so a play can set the
connection once with ``module_defaults``:

.. code-block:: yaml

   - hosts: localhost
     module_defaults:
       group/benemon.nomad.nomad:
         address: https://nomad.example.com:4646
         token: "{{ nomad_token }}"
     tasks:
       - benemon.nomad.nomad_namespace:
           name: web
           description: Web tier

The :ansplugin:`benemon.nomad.nomad_variable#lookup` lookup, the
:ansplugin:`benemon.nomad.nomad#inventory` inventory plugin and the
:ansplugin:`benemon.nomad.nomad_exec#connection` connection plugin are outside
the action group and do not see ``module_defaults``. Pass their connection
options as keyword arguments, inventory file options or ``ansible_nomad_*``
host variables, or set the environment variables.

How the modules behave
----------------------

A resource module reads the resource first and reports ``changed`` only when
the server's state differs from the options that were set. An option left out
keeps its current value on the server. A dict option that is set replaces the
whole nested structure. Every module supports check mode. Every resource
module supports diff mode.

:ansplugin:`benemon.nomad.nomad_allocation#module` acts on an allocation
rather than converging a resource. A restart and a signal always report a
change and return no diff.

Returned resources are the Nomad API documents with the API's field names, so
``result.namespace.Name`` and ``result.job.TaskGroups`` read as the
`API documentation <https://developer.hashicorp.com/nomad/api-docs>`_ describes
them.

A request the server refuses fails a module's task with the server's message
in ``msg`` and the HTTP status in ``status_code``. The lookup, the inventory
plugin and the connection plugin raise an error with the server's message and
no ``status_code``. See
:ref:`ansible_collections.benemon.nomad.docsite.enterprise` for the responses a
Community server gives to Enterprise requests.
